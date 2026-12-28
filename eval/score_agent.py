"""Grade the agent on the golden questions.

    make score                    every question once
    make score SET=heldout        the unseen questions (see the rules in eval/heldout_questions.yaml)
    make score Q=q011             one question
    make score N=3                every question 3 times (the model does not always answer the same)
    make score PROMPT=6c499cf     use agent/prompts.py from an older git commit, to compare fairly
    make score NOTE="new rule"    write a note next to the score

The correct answer is recomputed from the golden SQL each time, so it never goes stale.
Details go to eval/runs/, one line per full run goes to eval/scores.csv.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import time

import psycopg

from agent import prompts
from agent.db import run_query
from agent.graph import DEFAULT_MODEL, build_graph, make_llm
from eval.compare import same_table
from eval.run_golden import HERE, SETS, load_questions, print_table

RUNS, SCORES = HERE / "runs", HERE / "scores.csv"


def grade(graph, question: dict, expected: dict | None) -> dict:
    started = time.monotonic()
    try:
        state = graph.invoke({"question": question["question"]})
    except psycopg.OperationalError:
        raise
    except Exception as e:  # e.g. rate limit: count it as a failure but keep going
        state = {"error": f"{type(e).__name__}: {e}"}
    got = state.get("result")
    if state.get("error"):
        reason = state["error"]
    elif question.get("refuse"):
        reason = "should have refused: the data cannot answer this" if got else ""
    elif not got:
        reason = "refused: " + state.get("answer", "")
    elif not same_table(expected, got, question.get("must_match")):
        reason = "different result"
    else:
        reason = ""
    return {"id": question["id"], "passed": not reason, "reason": reason, "sql": state.get("sql", ""),
            "got": got, "attempts": state.get("attempts", 0), "tokens": state.get("tokens", 0),
            "seconds": round(time.monotonic() - started, 1)}


def show_failure(question: dict, expected: dict | None, r: dict) -> None:
    print(f"\n{'=' * 70}\n[{r['id']}] {question['question']}\nReason: {r['reason'][:300]}")
    print(f"\nAgent SQL:\n{r['sql'] or '(none)'}")
    if expected:
        print(f"\nExpected (must match: {', '.join(question.get('must_match') or expected['columns'])}):")
        print_table(expected["columns"], expected["rows"], limit=5)
    if r["got"] and r["got"]["rows"]:
        print("\nAgent got:")
        print_table(r["got"]["columns"], r["got"]["rows"], limit=5)


def prompt_from_commit(ref: str):
    """The sql_system_prompt function as it was in an older commit. Nothing on disk changes."""
    shown = subprocess.run(["git", "show", f"{ref}:agent/prompts.py"], cwd=HERE.parent,
                           capture_output=True, text=True, encoding="utf-8")
    if shown.returncode:
        raise RuntimeError(f"Cannot read agent/prompts.py from commit {ref}: {shown.stderr.strip()}")
    old = {"__name__": "old_prompts", "__file__": prompts.__file__}
    exec(compile(shown.stdout, f"{ref}:agent/prompts.py", "exec"), old)
    return old["sql_system_prompt"]


def summarize(results: list[dict], per_round: int) -> str:
    """Total score, the score of each round, and how often each failed question failed."""
    passed, total = sum(r["passed"] for r in results), len(results)
    lines = [f"Score: {passed}/{total} = {100 * passed / total:.1f}%"]
    if total > per_round:
        rounds = [results[i:i + per_round] for i in range(0, total, per_round)]
        lines.append("Each round: " + ", ".join(f"{sum(r['passed'] for r in one)}/{per_round}" for one in rounds))
    failed: dict[str, int] = {}
    for r in results:
        if not r["passed"]:
            failed[r["id"]] = failed.get(r["id"], 0) + 1
    if failed:
        lines.append("Failed: " + ", ".join(f"{q} ({n} of {total // per_round})" for q, n in failed.items()))
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=SETS, default="seed")
    parser.add_argument("--only")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--prompt", metavar="COMMIT", help="use agent/prompts.py from this git commit")
    parser.add_argument("--note", default="")
    args = parser.parse_args(argv)

    questions = [q for q in load_questions(SETS[args.set]) if args.only in (None, q["id"])]
    if not questions:
        print(f"No question with id {args.only}.", file=sys.stderr)
        return 1
    model = os.environ.get("AGENT_MODEL") or DEFAULT_MODEL
    try:
        expected = {q["id"]: None if q.get("refuse") else run_query(q["sql"].strip().rstrip(";"))
                    for q in questions}
        system_prompt = prompt_from_commit(args.prompt) if args.prompt else prompts.sql_system_prompt
        graph = build_graph(make_llm(), system_prompt=system_prompt, with_answer=False)
        print(f"Model: {model}   Prompt: {args.prompt or 'current'}   Questions: {args.set}\n")
        results, failures = [], {}
        for _ in range(args.repeat):
            for q in questions:
                r = grade(graph, q, expected[q["id"]])
                results.append(r)
                if not r["passed"]:
                    failures.setdefault(q["id"], (q, r))
                print(f"{'PASS' if r['passed'] else 'FAIL'}  {q['id']}  {r['seconds']:>5}s  "
                      f"attempts={r['attempts']}  {q['question'][:70]}", flush=True)
    except psycopg.OperationalError as e:
        print(f"Cannot reach the database. Is Docker Desktop open? Try 'make db'.\n{e}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1

    for q, r in failures.values():
        show_failure(q, expected[q["id"]], r)

    passed, total = sum(r["passed"] for r in results), len(results)
    accuracy = round(100 * passed / total, 1)
    seconds = round(sum(r["seconds"] for r in results) / total, 1)
    tokens = sum(r["tokens"] for r in results)
    print(f"\n{'=' * 70}\n{summarize(results, len(questions))}\navg {seconds}s   {tokens:,} tokens")

    if args.only is None:
        now = dt.datetime.now()
        RUNS.mkdir(exist_ok=True)
        (RUNS / f"{now:%Y%m%d-%H%M%S}_{model}.json").write_text(
            json.dumps({"model": model, "set": args.set, "prompt": args.prompt or "current", "note": args.note,
                        "accuracy": accuracy, "results": results},
                       indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        new_file = not SCORES.exists()
        with open(SCORES, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if new_file:
                writer.writerow(["time", "model", "passed", "total", "accuracy_pct", "avg_seconds", "tokens", "note"])
            writer.writerow([f"{now:%Y-%m-%d %H:%M}", model, passed, total, accuracy, seconds, tokens,
                             args.note if args.set == "seed" else f"[{args.set}] {args.note}".strip()])
        print("Saved to eval/scores.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

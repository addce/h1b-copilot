"""Run every question in the golden set and save the real answers.

Usage:
    make golden            run all questions
    make golden Q=q006     run one question
    make golden SET=heldout   run eval/heldout_questions.yaml instead

The SQL runs as agent_ro, the same read-only login the AI agent will use, so a
question that works here also works under the agent's limits (5 s timeout).
Results go to eval/golden_results.json.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import psycopg
import yaml

HERE = Path(__file__).resolve().parent
QUESTIONS = HERE / "seed_questions.yaml"
SETS = {"seed": QUESTIONS, "heldout": HERE / "heldout_questions.yaml"}
RESULTS = HERE / "golden_results.json"


def load_questions(path: Path) -> list[dict]:
    """Read the YAML and stop early on the usual typing mistakes."""
    items = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    problems, seen = [], set()
    for i, q in enumerate(items, start=1):
        name = q.get("id") or f"item {i}"
        for field in ("id", "question") if q.get("refuse") else ("id", "question", "sql"):
            if not q.get(field):
                problems.append(f"{name}: missing '{field}'")
        if q.get("id") in seen:
            problems.append(f"{name}: id is used twice")
        seen.add(q.get("id"))
        if q.get("sql") and not re.match(r"\s*(select|with)\b", q["sql"], re.IGNORECASE):
            problems.append(f"{name}: sql must start with SELECT or WITH")
    if problems:
        raise ValueError("\n".join(problems))
    return items


def to_json_value(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def print_table(columns: list[str], rows: list[list], limit: int = 12) -> None:
    text = [["" if v is None else str(v) for v in row] for row in rows[:limit]]
    widths = [max(len(c), *(len(r[i]) for r in text)) for i, c in enumerate(columns)]
    print("  " + " | ".join(c.ljust(w) for c, w in zip(columns, widths)))
    print("  " + "-+-".join("-" * w for w in widths))
    for r in text:
        print("  " + " | ".join(v.ljust(w) for v, w in zip(r, widths)))
    if len(rows) > limit:
        print(f"  ... {len(rows) - limit} more rows")


def connect():
    password = os.environ.get("AGENT_RO_PASSWORD")
    if not password:
        sys.exit("AGENT_RO_PASSWORD is not set. Run this with 'make golden'.")
    try:
        return psycopg.connect(
            host=os.environ.get("DB_HOST", "127.0.0.1"),
            port=int(os.environ.get("DB_PORT", "5432")),
            dbname=os.environ.get("POSTGRES_DB", "h1b"),
            user="agent_ro",
            password=password,
            autocommit=True,
            connect_timeout=5,
        )
    except psycopg.OperationalError as e:
        sys.exit(f"Cannot connect to the database. Is Docker Desktop open? Try 'make db'.\n{e}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="run a single question id, e.g. q006")
    parser.add_argument("--set", choices=SETS, default="seed")
    args = parser.parse_args(argv)

    try:
        questions = [q for q in load_questions(SETS[args.set]) if not q.get("refuse")]
    except (ValueError, yaml.YAMLError) as e:
        print(f"Problem in {SETS[args.set].name}:\n{e}", file=sys.stderr)
        return 1
    if args.only:
        questions = [q for q in questions if q["id"] == args.only]
        if not questions:
            print(f"No question with id {args.only}. Did you save the file?", file=sys.stderr)
            return 1

    saved = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    failed = []
    with connect() as conn:
        for q in questions:
            print(f"\n[{q['id']}] {q['question']}")
            try:
                cur = conn.execute(q["sql"])
                columns = [d.name for d in cur.description]
                rows = [[to_json_value(v) for v in row] for row in cur.fetchall()]
            except psycopg.Error as e:
                print(f"  ERROR: {str(e).strip()}")
                failed.append(q["id"])
                continue
            if not rows:
                print("  EMPTY: 0 rows. Check the spelling of names, cities and codes.")
                failed.append(q["id"])
                continue
            print_table(columns, rows)
            saved[q["id"]] = {"columns": columns, "rows": rows}

    RESULTS.write_text(json.dumps(saved, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\n{len(questions) - len(failed)} ok, {len(failed)} failed" + (f": {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

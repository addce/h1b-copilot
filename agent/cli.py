"""Ask one question from the terminal:  make ask Q="Which city pays entry-level software engineers the most?" """
from __future__ import annotations

import sys
import time

import psycopg

from agent.graph import ask
from eval.run_golden import print_table


def main() -> int:
    question = " ".join(sys.argv[1:]).strip() or input("Question: ").strip()
    if not question:
        print('Usage: make ask Q="your question"', file=sys.stderr)
        return 1
    started = time.monotonic()
    try:
        state = ask(question)
    except psycopg.OperationalError as e:
        print(f"Cannot reach the database. Is Docker Desktop open? Try 'make db'.\n{e}", file=sys.stderr)
        return 1
    except Exception as e:  # wrong key, no quota, unknown model, no network
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1

    if state.get("sql"):
        print(f"\nSQL (attempt {state['attempts']}):\n{state['sql']}\n")
    if state.get("result") and state["result"]["rows"]:
        print_table(state["result"]["columns"], state["result"]["rows"])
    print(f"\n{state['answer']}\n")
    print(f"[{time.monotonic() - started:.1f}s, {state.get('tokens', 0):,} tokens]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

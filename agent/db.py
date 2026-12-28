"""Database access for the agent, always through the read-only login agent_ro."""
from __future__ import annotations

import os

import psycopg

from agent.sql_guard import MAX_ROWS, limit_rows
from eval.run_golden import to_json_value


def connect() -> psycopg.Connection:
    password = os.environ.get("AGENT_RO_PASSWORD")
    if not password:
        raise RuntimeError("AGENT_RO_PASSWORD is not set. Start the agent with 'make ask'.")
    return psycopg.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "h1b"),
        user="agent_ro",
        password=password,
        autocommit=True,
        connect_timeout=5,
    )


def run_query(sql: str) -> dict:
    """Run checked SQL. Returns {"columns", "rows", "truncated"}; raises psycopg.Error."""
    with connect() as conn:
        try:
            cur = conn.execute(limit_rows(sql))
        except psycopg.errors.QueryCanceled:
            # Right after a reboot the data is not in memory yet and the first query can hit
            # the 5 s limit. The second try reads from cache, so retry once before giving up.
            cur = conn.execute(limit_rows(sql))
        columns = [d.name for d in cur.description]
        rows = [[to_json_value(v) for v in row] for row in cur.fetchall()]
    return {"columns": columns, "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS}


def column_notes(table: str) -> list[tuple[str, str, str]]:
    """(name, type, comment) for each column, read from the live database."""
    with connect() as conn:
        return conn.execute(
            """
            SELECT attname, format_type(atttypid, atttypmod), coalesce(col_description(attrelid, attnum), '')
            FROM pg_attribute
            WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped
            ORDER BY attnum
            """,
            (table,),
        ).fetchall()

"""Check SQL written by the model BEFORE it reaches the database.

The database login is already read-only, so this is the second line of defence.
It stops what a read-only login still allows: several statements in one string,
switching off the query timeout, and reading system tables.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"h1b_filings", "employer_year_stats", "lca_cases"}
BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "set_config", "current_setting",
                             "query_to_xml", "table_to_xml", "database_to_xml", "schema_to_xml")
MAX_ROWS = 200


class UnsafeSQL(ValueError):
    """The message is sent back to the model, so it should say how to fix the query."""


def check_sql(sql: str) -> str:
    """Return the cleaned SQL, or raise UnsafeSQL."""
    try:
        statements = [s for s in sqlglot.parse(sql, dialect="postgres") if s is not None]
    except sqlglot.errors.SqlglotError as e:
        raise UnsafeSQL(f"This is not valid PostgreSQL: {str(e).splitlines()[0]}") from e

    if len(statements) != 1:
        raise UnsafeSQL("Write exactly one SELECT statement.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL("Only SELECT queries are allowed.")
    if tree.find(exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
                 exp.Alter, exp.Command, exp.Into, exp.Lock):
        raise UnsafeSQL("The query must only read data.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if table.db and table.db.lower() != "public":
            raise UnsafeSQL(f"Schema {table.db} is not allowed.")
        if name and name not in ALLOWED_TABLES | cte_names:
            raise UnsafeSQL(f"Table {name} is not allowed. Use only: {', '.join(sorted(ALLOWED_TABLES))}.")

    for func in tree.find_all(exp.Func):
        name = (func.name if isinstance(func, exp.Anonymous) else func.sql_name()).lower()
        if name.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"Function {name} is not allowed.")

    return sql.strip().rstrip(";").strip()


def limit_rows(sql: str, max_rows: int = MAX_ROWS) -> str:
    """Cap the result size without touching the query itself. One extra row tells us it was cut."""
    return f"SELECT * FROM (\n{sql}\n) AS agent_query LIMIT {max_rows + 1}"

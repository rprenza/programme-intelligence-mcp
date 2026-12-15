"""Schema and guarded SQL tools.

`guardrails.validate` from schedule-copilot is the first check. It has known gaps (see PLAN.md, R1), so this
module adds its own limits inside SQLite: allowed tables, value size, row count and run time.
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from schedule_copilot.db import SCHEMA_DOC, Database
from schedule_copilot.guardrails import ALLOWED_TABLES, UnsafeSQL, validate
from sqlglot.errors import SqlglotError

from programme_mcp.analysis import AnalysisError
from programme_mcp.tools.common import MAX_ROWS, Result, Services, add_tool, cite

MAX_SQL_CHARS = 4_000
MAX_VALUE_BYTES = 100_000
MAX_ERROR_CHARS = 300
TIME_LIMIT_S = 2.0

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_ACTIVITY_ID = re.compile(r"A\d{4}")
_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION}  # recursive queries are refused
_TABLES_HINT = f"Allowed tables: {', '.join(sorted(ALLOWED_TABLES))}."


def _authorize(action: int, table: str | None, *_: str | None) -> int:
    """SQLite calls this for every access in a query. Anything not listed is refused."""
    if action in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and (table or "").lower() in ALLOWED_TABLES:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _validated(sql: str) -> str:
    if len(sql) > MAX_SQL_CHARS:
        raise AnalysisError(f"The query is longer than {MAX_SQL_CHARS} characters.", "Send a shorter query.")
    try:
        return validate(sql)
    except (UnsafeSQL, SqlglotError) as exc:
        message = _ANSI.sub("", str(exc))[:MAX_ERROR_CHARS]
        raise AnalysisError(f"Query rejected: {message}", f"Send one SELECT. {_TABLES_HINT}") from exc
    except RecursionError as exc:
        raise AnalysisError("The query is nested too deeply.", "Send a simpler query.") from exc


def _explain(exc: sqlite3.Error) -> AnalysisError:
    """Turn a SQLite error into one the client model can act on."""
    message = str(exc)
    if "interrupted" in message:
        return AnalysisError("The query took too long and was stopped.", "Add filters or remove a join.")
    if "prohibited" in message or "not authorized" in message:
        return AnalysisError("The query uses a table or feature that is not allowed.",
                             f"{_TABLES_HINT} Recursive queries are not allowed.")
    if "too big" in message:
        return AnalysisError("The query builds a value that is too large.", "Return fewer or smaller values.")
    return AnalysisError(f"The query failed: {message}", "Call get_schema for the table and column names.")


def run_guarded(
    db_path: Path, sql: str, time_limit_s: float = TIME_LIMIT_S
) -> tuple[str, list[str], list[tuple]]:
    """Validate and run one SELECT. Returns the SQL that ran, the columns, and at most MAX_ROWS + 1 rows."""
    safe_sql = _validated(sql)
    with closing(Database(db_path).con) as con:
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
        con.set_authorizer(_authorize)
        deadline = time.monotonic() + time_limit_s
        con.set_progress_handler(lambda: time.monotonic() > deadline, 1_000)
        try:
            cursor = con.execute(safe_sql)
            return safe_sql, [d[0] for d in cursor.description], cursor.fetchmany(MAX_ROWS + 1)
        except sqlite3.Error as exc:
            raise _explain(exc) from exc


def _json_value(value: Any) -> Any:
    return value.hex() if isinstance(value, bytes) else value


def register(mcp: MCPServer, services: Services) -> None:
    """Add the schema and SQL tools to the server."""

    @add_tool(mcp, "Get the database schema")
    def get_schema() -> Result:
        """Get the tables, columns and rules of the programme database. Call this before query_programme."""
        return {
            "schema": SCHEMA_DOC,
            "limits": {"statements": "one SELECT", "max_rows": MAX_ROWS, "time_limit_seconds": TIME_LIMIT_S},
            "citations": [],
        }

    @add_tool(mcp, "Query the programme with SQL")
    def query_programme(
        sql: Annotated[str, Field(description="One read-only SQLite SELECT. Include activity_id if you can.")],
    ) -> Result:
        """Run one read-only SQL query. Use it only when no other tool answers the question.

        Dates are ISO text: use julianday() for date differences. Returns at most 50 rows, as lists in the
        order of `columns`. If the query is wrong, the error says what to fix.
        """
        executed, columns, rows = run_guarded(services.db_path, sql)
        shown = [[_json_value(v) for v in row] for row in rows[:MAX_ROWS]]
        truncated = len(rows) > MAX_ROWS
        result: Result = {"executed_sql": executed, "columns": columns, "rows": shown,
                          "rows_returned": len(shown), "truncated": truncated}
        if truncated:
            result["hint"] = "There are more rows. Add a WHERE clause, or use COUNT(*) for the total."
        ids = (v for row in shown for v in row if isinstance(v, str) and _ACTIVITY_ID.fullmatch(v))
        return result | {"citations": cite(ids)}

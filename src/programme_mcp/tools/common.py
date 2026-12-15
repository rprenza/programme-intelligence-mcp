"""Shared parts of every tool: data access, error handling, row limits and citations."""
from __future__ import annotations

import functools
import weakref
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from schedule_copilot.db import Database
from schedule_copilot.retriever import Retriever

from programme_mcp.analysis import AnalysisError
from programme_mcp.config import Settings
from programme_mcp.gate import current_access

Result = dict[str, Any]
MAX_ROWS = 50

# Argument types shared by several tools. The client model reads the descriptions.
Revision = Annotated[str, Field(description="Programme revision id, for example R02.")]
MaxRows = Annotated[int, Field(description=f"Rows to return, 1 to {MAX_ROWS}. Fewer rows cost less.")]


@dataclass(frozen=True)
class Services:
    """Everything a tool needs to read the project data."""

    db: Database
    db_path: Path
    retriever: Retriever
    docs_dir: Path

    @classmethod
    def open(cls, settings: Settings) -> Services:
        for path in (settings.db_path, settings.docs_dir):
            if not path.exists():
                raise FileNotFoundError(f"Project data not found: {path}")
        services = cls(
            db=Database(settings.db_path),
            db_path=settings.db_path,
            retriever=Retriever(settings.docs_dir),
            docs_dir=settings.docs_dir,
        )
        weakref.finalize(services, services.db.con.close)  # close the database when the server is gone
        return services


def error(message: str, hint: str = "") -> Result:
    """An error the client model can read and act on."""
    return {"error": message, "hint": hint}


def add_tool(mcp: MCPServer, title: str) -> Callable[[Callable[..., Result]], Callable[..., Result]]:
    """Register a read-only tool. Refused calls and known problems become an error result, not a stack trace."""

    def decorate(fn: Callable[..., Result]) -> Callable[..., Result]:
        @functools.wraps(fn)
        def safe(*args: Any, **kwargs: Any) -> Result:
            access = current_access()
            if access.reason:
                return error(access.reason, access.hint)
            try:
                return fn(*args, **kwargs)
            except AnalysisError as exc:
                return error(str(exc), exc.hint)

        hints = ToolAnnotations(title=title, read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                                open_world_hint=False)
        return mcp.tool(title=title, annotations=hints)(safe)

    return decorate


def check_max_rows(max_rows: int, name: str = "max_rows") -> int:
    if not 1 <= max_rows <= MAX_ROWS:
        raise AnalysisError(f"{name} must be between 1 and {MAX_ROWS}.", "Use filters to see other rows.")
    return max_rows


def cite(ids: Iterable[str]) -> list[str]:
    """Citation labels without duplicates, in first-seen order: [A0061] or [progress_report_nov.md#1]."""
    return [f"[{i}]" for i in dict.fromkeys(ids)]


def pick(row: Result, *keys: str) -> Result:
    return {k: row[k] for k in keys}

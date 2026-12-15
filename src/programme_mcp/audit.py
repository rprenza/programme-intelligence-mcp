"""Audit log: one JSON line for every tool call, resource read and prompt.

Tokens are never written. Long text is shortened, because a draft report can be several pages.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import traceback
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_TEXT_CHARS = 300

# The lists that hold the result rows of each tool.
_ROW_LISTS = {
    "list_revisions": ("revisions",),
    "compare_revisions": ("slipped", "became_critical", "stopped_being_critical", "float_erosion"),
    "explain_activity": ("drivers", "related_documents"),
    "lookahead": ("activities",),
    "check_data_quality": ("issues",),
    "query_programme": ("rows",),
    "search_documents": ("results",),
    "verify_citations": ("verified", "unverified"),
}


def count_rows(tool: str, result: Mapping[str, Any]) -> int:
    """How many result rows the client received."""
    if tool == "get_critical_path":
        return sum(len(s["activities"]) for s in result.get("segments", []))
    return sum(len(result.get(name) or []) for name in _ROW_LISTS.get(tool, ()))


def redact(text: str, secrets: Iterable[str]) -> str:
    """Replace every token in a text. Longer tokens go first, in case one contains another."""
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return text


_log_secrets: set[str] = set()


def redact_server_logs(secrets: Iterable[str]) -> None:
    """Keep tokens out of all Python logging in this process, libraries included.

    The MCP SDK logs text that clients send, such as unknown tool names, and a client could send a token there.
    """
    first_call = not _log_secrets
    _log_secrets.update(secrets)
    if not first_call:
        return
    make_record = logging.getLogRecordFactory()

    def make_safe_record(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = make_record(*args, **kwargs)
        try:
            text = record.getMessage()
        except (TypeError, ValueError):  # a badly formed log call: show the message without its values
            record.msg, record.args = redact(str(record.msg), _log_secrets), ()
            return record
        if record.exc_info and record.exc_info[0]:
            text += "\n" + "".join(traceback.format_exception(*record.exc_info))
        if any(secret in text for secret in _log_secrets):
            record.msg, record.args, record.exc_info = redact(text, _log_secrets), (), None
        return record

    logging.setLogRecordFactory(make_safe_record)


class AuditLog:
    """Appends JSON lines to a file. With `echo`, also writes them to stderr for cloud log collectors."""

    def __init__(self, path: Path, secrets: Iterable[str] = (), echo: bool = False) -> None:
        self._path = path
        self._secrets = tuple(secrets)
        self._echo = echo
        self._lock = threading.Lock()

    def _clean(self, value: Any) -> Any:
        """Remove tokens first, then shorten. The other order could leave part of a token."""
        if isinstance(value, str):
            value = redact(value, self._secrets)
            extra = len(value) - MAX_TEXT_CHARS
            return f"{value[:MAX_TEXT_CHARS]}... [{extra} more characters]" if extra > 0 else value
        if isinstance(value, Mapping):
            return {self._clean(str(k)): self._clean(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self._clean(v) for v in value]
        return value

    def write(self, *, role: str, tool: str, arguments: Any, status: str, duration_ms: float,
              rows: int = 0, reply_chars: int = 0, error: str | None = None) -> None:
        """Add one line. A full disk must not stop the server, so a failed write is only reported."""
        entry = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "role": role,
            "tool": self._clean(tool),
            "arguments": self._clean(arguments),
            "status": status,
            "rows": rows,
            "reply_chars": reply_chars,
            "duration_ms": round(duration_ms, 1),
            "error": self._clean(error),
        }
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            if self._echo:
                print(line, file=sys.stderr, flush=True)
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as file:
                    file.write(line + "\n")
            except OSError as exc:
                print(f"Audit log not written: {exc}", file=sys.stderr, flush=True)

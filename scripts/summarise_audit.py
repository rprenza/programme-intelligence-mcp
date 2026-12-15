"""Print a table from the audit log: calls, problems, speed and reply size for each tool.

Usage:  python scripts/summarise_audit.py [path to audit.jsonl]
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from statistics import mean
from typing import Any

DEFAULT_LOG = Path(__file__).resolve().parents[1] / "logs" / "audit.jsonl"
HEADERS = ("Tool", "Calls", "OK", "Errors", "Refused", "Avg ms", "Avg rows", "Avg reply chars")


def read_entries(lines: Iterable[str]) -> tuple[list[dict[str, Any]], int]:
    """Parse the log. Returns the entries and the number of lines that could not be read."""
    entries, bad = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            entry["tool"], entry["status"], entry["duration_ms"]  # noqa: B018 - required fields
            entries.append(entry)
        except (json.JSONDecodeError, KeyError, TypeError):
            bad += 1
    return entries, bad


def _row(name: str, entries: list[dict[str, Any]]) -> list[str]:
    status = [e["status"] for e in entries]
    ok = [e for e in entries if e["status"] == "ok"]  # averages use successful calls only

    def average(key: str) -> str:
        return f"{mean(e.get(key) or 0 for e in ok):.1f}" if ok else "-"

    refused = status.count("denied") + status.count("rate_limited")
    errors = len(status) - len(ok) - refused
    return [name, str(len(entries)), str(len(ok)), str(errors), str(refused),
            average("duration_ms"), average("rows"), average("reply_chars")]


def summary_table(entries: list[dict[str, Any]]) -> str:
    """A Markdown table, most used tool first."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        groups[entry["tool"]].append(entry)
    rows = [_row(name, groups[name]) for name in sorted(groups, key=lambda n: (-len(groups[n]), n))]
    rows.append(_row("Total", entries))
    lines = [HEADERS, ["---"] * len(HEADERS), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LOG
    if not path.exists():
        sys.exit(f"No audit log at {path}. Call some tools first.")
    entries, bad = read_entries(path.read_text(encoding="utf-8").splitlines())
    print(summary_table(entries))
    if bad:
        print(f"\n{bad} lines could not be read.")


if __name__ == "__main__":
    main()

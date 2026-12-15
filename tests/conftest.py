"""Shared fixtures: the real sample DB, and small hand-made DBs for edge cases."""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from schedule_copilot.db import Database

ACTIVITY_COLUMNS = (
    "revision_id TEXT, activity_id TEXT, name TEXT, wbs_code TEXT, discipline TEXT, zone TEXT, level TEXT, "
    "planned_start TEXT, planned_finish TEXT, duration_days INT, total_float_days INT, "
    "percent_complete REAL, status TEXT, is_critical INT"
)


def act(aid: str, start: str | None, finish: str | None, tf: int | None = 0, rev: str = "T1",
        status: str = "Not started", discipline: str = "MEP", zone: str = "North") -> tuple:
    """One activity row for a hand-made DB."""
    critical = int(tf is not None and tf <= 0)
    return (rev, aid, f"Task {aid}", "5", discipline, zone, "L01", start, finish, 5, tf, 0.0, status,
            critical)


def link(pred: str, succ: str, kind: str = "FS", lag: int = 0, rev: str = "T1") -> tuple:
    return (pred, succ, kind, lag, rev)


@pytest.fixture(autouse=True, scope="session")
def audit_file(tmp_path_factory) -> Path:
    """Keep test calls out of the real audit log."""
    path = tmp_path_factory.mktemp("logs") / "audit.jsonl"
    os.environ["AUDIT_LOG"] = str(path)
    return path


@pytest.fixture(scope="session")
def db() -> Iterator[Database]:
    """The synthetic sample programme from schedule-copilot, opened read-only."""
    database = Database()
    yield database
    database.con.close()


@pytest.fixture
def make_db(tmp_path: Path) -> Iterator[Callable[..., Database]]:
    """Build a small DB with the real schema and open it read-only."""
    opened: list[Database] = []

    def build(activities: list[tuple], links: list[tuple] = (),
              revisions: tuple[tuple, ...] = (("T1", "2026-01-01", "test"),)) -> Database:
        path = tmp_path / "test.db"
        con = sqlite3.connect(path)
        con.execute(f"CREATE TABLE activities ({ACTIVITY_COLUMNS})")
        con.execute("CREATE TABLE relationships "
                    "(pred_id TEXT, succ_id TEXT, link_type TEXT, lag_days INT, revision_id TEXT)")
        con.execute("CREATE TABLE revisions (revision_id TEXT, data_date TEXT, description TEXT)")
        con.executemany(f"INSERT INTO activities VALUES ({','.join('?' * 14)})", activities)
        con.executemany("INSERT INTO relationships VALUES (?,?,?,?,?)", links)
        con.executemany("INSERT INTO revisions VALUES (?,?,?)", revisions)
        con.commit()
        con.close()
        opened.append(Database(path))
        return opened[-1]

    yield build
    for database in opened:
        database.con.close()


@pytest.fixture
def broken_db(make_db) -> Database:
    """One of each fault: duplicate id, loop, missing date, finish before start, link to nowhere."""
    return make_db(
        [
            act("A0001", "2026-01-01", "2026-01-05"),
            act("A0002", "2026-01-05", "2026-01-10"),
            act("A0002", "2026-01-06", "2026-01-11"),  # duplicate id
            act("A0003", "2026-01-10", "2026-01-12"),  # loop A0003 -> A0004 -> A0005 -> A0003
            act("A0004", "2026-01-12", "2026-01-14"),
            act("A0005", "2026-01-14", "2026-01-16"),
            act("A0006", None, "2026-01-20"),  # missing date
            act("A0007", "2026-01-25", "2026-01-21"),  # finish before start
            act("A0008", "not a date", "2026-01-30"),  # invalid date
        ],
        [
            link("A0001", "A0002"), link("A0002", "A0003"), link("A0003", "A0004"), link("A0004", "A0005"),
            link("A0005", "A0003"), link("A0005", "A0006"), link("A0006", "A0007"), link("A0007", "A0008"),
            link("A0008", "A9999"),  # link to an unknown activity
        ],
    )

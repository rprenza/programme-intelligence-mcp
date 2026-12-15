"""Deterministic programme analysis: revision diff, critical path, drivers, data quality, lookahead.

Rules for this module:
- No LLM, no network, no writes.
- "Today" is the data date of the revision. The system clock is never used.
- Days are calendar days. The database holds no working calendar.
- Every activity row carries `revision_id` and `activity_id`, so it can be cited.
- Every list has an explicit sort order, so the same input gives the same output.
"""
from __future__ import annotations

import heapq
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from schedule_copilot.db import Database

Row = dict[str, Any]
Graph = dict[str, set[str]]

COMPLETED = "Completed"
BLOCKING, WARNING = "blocking", "warning"
MAX_WEEKS = 52

# Link type -> (successor date, predecessor date) that the link ties together.
_LINK_DATES = {
    "FS": ("planned_start", "planned_finish"),
    "SS": ("planned_start", "planned_start"),
    "FF": ("planned_finish", "planned_finish"),
    "SF": ("planned_finish", "planned_start"),
}


class AnalysisError(ValueError):
    """A problem the caller can fix. `hint` says how."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


# -- loading ---------------------------------------------------------------------------------


def _query(db: Database, sql: str, params: tuple[Any, ...] = ()) -> list[Row]:
    cur = db.con.execute(sql, params)
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, values, strict=True)) for values in cur.fetchall()]


def _revision(db: Database, revision_id: str) -> Row:
    """Return the revision row, or raise an error that lists the valid ids."""
    revisions = _query(
        db, "SELECT revision_id, data_date, description FROM revisions ORDER BY data_date, revision_id"
    )
    for rev in revisions:
        if rev["revision_id"] == revision_id:
            return rev
    valid = ", ".join(r["revision_id"] for r in revisions) or "none"
    raise AnalysisError(f"Unknown revision '{revision_id}'.", f"Valid revisions: {valid}.")


def _activity_rows(db: Database, revision_id: str) -> list[Row]:
    return _query(
        db,
        "SELECT * FROM activities WHERE revision_id = ? ORDER BY activity_id, planned_start, planned_finish",
        (revision_id,),
    )


def _by_id(rows: Iterable[Row]) -> dict[str, Row]:
    """Index rows by activity id. If an id is duplicated, the first row wins."""
    index: dict[str, Row] = {}
    for row in rows:
        index.setdefault(row["activity_id"], row)
    return index


def _links(db: Database, revision_id: str) -> list[Row]:
    return _query(
        db,
        "SELECT pred_id, succ_id, link_type, lag_days FROM relationships WHERE revision_id = ? "
        "ORDER BY pred_id, succ_id, link_type, lag_days",
        (revision_id,),
    )


# -- small helpers ---------------------------------------------------------------------------


def _date(value: Any) -> date | None:
    """Parse an ISO date. Missing or invalid values return None."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _days_between(earlier: Any, later: Any) -> int | None:
    start, end = _date(earlier), _date(later)
    return (end - start).days if start and end else None


def _latest_finish(rows: Iterable[Row]) -> str | None:
    finishes = [d for d in (_date(r["planned_finish"]) for r in rows) if d]
    return max(finishes).isoformat() if finishes else None


def _link_gap(link: Row, activities: dict[str, Row]) -> int | None:
    """Days between the two linked dates, minus lag. A negative gap means the dates break the link."""
    pred, succ = activities.get(link["pred_id"]), activities.get(link["succ_id"])
    fields = _LINK_DATES.get(link["link_type"])
    if not pred or not succ or not fields:
        return None
    gap = _days_between(pred[fields[1]], succ[fields[0]])
    return None if gap is None else gap - (link["lag_days"] or 0)


def _float_key(row: Row) -> float:
    """Sort key for total float: lowest first, missing last."""
    value = row["total_float_days"]
    return float("inf") if value is None else value


def _brief(row: Row) -> Row:
    """The activity fields that every list returns."""
    keys = ("revision_id", "activity_id", "name", "discipline", "zone", "level", "planned_start",
            "planned_finish", "total_float_days", "status")
    return {k: row[k] for k in keys} | {"is_critical": bool(row["is_critical"])}


# -- revision comparison ---------------------------------------------------------------------


def _resolve_filter(name: str, wanted: str | None, rows: Iterable[Row]) -> str | None:
    """Match a filter value without case. Unknown values raise an error that lists the valid ones."""
    if wanted is None:
        return None
    valid = sorted({r[name] for r in rows if r[name]})
    for value in valid:
        if value.lower() == wanted.strip().lower():
            return value
    raise AnalysisError(f"Unknown {name} '{wanted}'.", f"Valid values: {', '.join(valid)}.")


def _diff_row(base: Row, current: Row) -> Row:
    """One activity, compared across two revisions."""
    base_float, current_float = base["total_float_days"], current["total_float_days"]
    has_float = base_float is not None and current_float is not None
    return {
        "revision_id": current["revision_id"],
        "base_revision_id": base["revision_id"],
        "activity_id": current["activity_id"],
        "name": current["name"],
        "discipline": current["discipline"],
        "zone": current["zone"],
        "level": current["level"],
        "status": current["status"],
        "base_finish": base["planned_finish"],
        "current_finish": current["planned_finish"],
        "slip_days": _days_between(base["planned_finish"], current["planned_finish"]),
        "base_float_days": base_float,
        "current_float_days": current_float,
        "float_drop_days": base_float - current_float if has_float else None,
        "was_critical": bool(base["is_critical"]),
        "is_critical": bool(current["is_critical"]),
    }


def _slip_order(row: Row) -> tuple[Any, ...]:
    """Largest slip first, then lowest float, then activity id."""
    current_float = row["current_float_days"]
    return (-row["slip_days"], float("inf") if current_float is None else current_float, row["activity_id"])


def _counts(rows: Iterable[Row], key: str) -> dict[str, int]:
    """Count rows by a column, in name order."""
    return dict(sorted(Counter(str(r[key]) for r in rows).items()))


def compare_revisions(
    db: Database,
    base: str,
    current: str,
    min_slip_days: int = 1,
    min_float_drop_days: int = 5,
    discipline: str | None = None,
    zone: str | None = None,
    include_completed: bool = True,
) -> Row:
    """Compare two revisions: slips, criticality changes, float erosion and a summary.

    A slip is the current finish minus the base finish, in calendar days. `include_completed=False`
    leaves out work that is complete in the current revision. Filters apply to every list and to the summary.
    """
    if min_slip_days < 1 or min_float_drop_days < 1:
        raise AnalysisError("Thresholds must be at least 1 day.", "Use min_slip_days=1 to see every slip.")
    base_rev, current_rev = _revision(db, base), _revision(db, current)
    if base_rev["data_date"] >= current_rev["data_date"]:
        raise AnalysisError(
            f"Base '{base}' is not earlier than current '{current}'.", "Put the older revision in `base`."
        )

    base_rows, current_rows = _activity_rows(db, base), _activity_rows(db, current)
    discipline = _resolve_filter("discipline", discipline, base_rows + current_rows)
    zone = _resolve_filter("zone", zone, base_rows + current_rows)

    def in_scope(row: Row) -> bool:
        return discipline in (None, row["discipline"]) and zone in (None, row["zone"])

    old = _by_id(r for r in base_rows if in_scope(r))
    new = _by_id(r for r in current_rows if in_scope(r))
    if not include_completed:
        done = {i for i, row in new.items() if row["status"] == COMPLETED}
        old = {i: row for i, row in old.items() if i not in done}
        new = {i: row for i, row in new.items() if i not in done}
    diffs = [_diff_row(old[i], new[i]) for i in sorted(old.keys() & new.keys())]
    dated = [d for d in diffs if d["slip_days"] is not None]

    slipped = sorted((d for d in dated if d["slip_days"] >= min_slip_days), key=_slip_order)
    became = [d for d in diffs if d["is_critical"] and not d["was_critical"]]
    stopped = [d for d in diffs if d["was_critical"] and not d["is_critical"]]
    eroded = sorted(
        (d for d in diffs if (d["float_drop_days"] or 0) >= min_float_drop_days),
        key=lambda d: (-d["float_drop_days"], d["current_float_days"], d["activity_id"]),
    )
    largest = slipped[0]["slip_days"] if slipped else 0

    return {
        "base": base_rev,
        "current": current_rev,
        "filters": {
            "min_slip_days": min_slip_days,
            "min_float_drop_days": min_float_drop_days,
            "discipline": discipline,
            "zone": zone,
            "include_completed": include_completed,
        },
        "summary": {
            "activities_compared": len(diffs),
            "slipped": len(slipped),
            "slipped_by_discipline": _counts(slipped, "discipline"),
            "slipped_by_zone": _counts(slipped, "zone"),
            "slipped_by_status": _counts(slipped, "status"),
            "largest_slip_days": largest,
            "largest_slip_activity_ids": [d["activity_id"] for d in slipped if d["slip_days"] == largest],
            "finishing_earlier": sum(d["slip_days"] < 0 for d in dated),
            "became_critical": len(became),
            "stopped_being_critical": len(stopped),
            "float_eroded": len(eroded),
            "latest_finish_base": _latest_finish(old.values()),
            "latest_finish_current": _latest_finish(new.values()),
        },
        "slipped": slipped,
        "became_critical": became,
        "stopped_being_critical": stopped,
        "float_erosion": eroded,
        "added_activity_ids": sorted(new.keys() - old.keys()),
        "removed_activity_ids": sorted(old.keys() - new.keys()),
        "not_comparable_activity_ids": [d["activity_id"] for d in diffs if d["slip_days"] is None],
    }


# -- single activities and revisions ---------------------------------------------------------


def list_revisions(db: Database) -> list[Row]:
    """All revisions, oldest first, with their activity counts."""
    return _query(
        db,
        "SELECT r.revision_id, r.data_date, r.description, COUNT(a.activity_id) AS activities "
        "FROM revisions r LEFT JOIN activities a ON a.revision_id = r.revision_id "
        "GROUP BY r.revision_id, r.data_date, r.description ORDER BY r.data_date, r.revision_id",
    )


def activity_change(db: Database, activity_id: str, revision: str) -> Row | None:
    """Compare one activity with the previous revision. None if there is nothing to compare with."""
    data_date = _revision(db, revision)["data_date"]
    earlier = [r["revision_id"] for r in list_revisions(db) if (r["data_date"] or "") < (data_date or "")]
    if not earlier:
        return None
    old = _by_id(_activity_rows(db, earlier[-1])).get(activity_id)
    new = _by_id(_activity_rows(db, revision)).get(activity_id)
    return _diff_row(old, new) if old and new else None


def activity_history(db: Database, activity_ids: Iterable[str]) -> dict[str, list[Row]]:
    """The stored facts for each activity in every revision, oldest first. Unknown ids are left out."""
    wanted = sorted(set(activity_ids))
    rows = _query(
        db,
        "SELECT a.* FROM activities a JOIN revisions r ON r.revision_id = a.revision_id "
        f"WHERE a.activity_id IN ({','.join('?' * len(wanted))}) "
        "ORDER BY a.activity_id, r.data_date, a.revision_id, a.planned_start, a.planned_finish",
        tuple(wanted),
    )
    history: dict[str, list[Row]] = {}
    for row in rows:
        history.setdefault(row["activity_id"], []).append(_brief(row))
    return history


# -- network logic ---------------------------------------------------------------------------


def _neighbours(links: Iterable[Row], nodes: Iterable[str]) -> tuple[Graph, Graph]:
    """Return (successors, predecessors) for links whose two ends are both in `nodes`."""
    allowed = set(nodes)
    succs: Graph = defaultdict(set)
    preds: Graph = defaultdict(set)
    for link in links:
        if link["pred_id"] in allowed and link["succ_id"] in allowed:
            succs[link["pred_id"]].add(link["succ_id"])
            preds[link["succ_id"]].add(link["pred_id"])
    return succs, preds


def _reachable(start: str, *graphs: Graph) -> set[str]:
    """All nodes reachable from `start` in one step or more. `start` is included only if it is in a loop."""
    seen: set[str] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        for graph in graphs:
            fresh = graph.get(node, set()) - seen
            seen |= fresh
            stack.extend(fresh)
    return seen


def _logic_order(nodes: set[str], activities: dict[str, Row], succs: Graph, preds: Graph) -> list[str]:
    """Order nodes by logic, then start date, then id. Nodes that depend on a loop come last, in id order."""

    def entry(node: str) -> tuple[str, str]:
        return (activities[node]["planned_start"] or "9999-12-31", node)

    waiting = {n: len(preds.get(n, set()) & nodes) for n in nodes}
    ready = [entry(n) for n in nodes if waiting[n] == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        _, node = heapq.heappop(ready)
        order.append(node)
        for succ in succs.get(node, set()) & nodes:
            waiting[succ] -= 1
            if waiting[succ] == 0:
                heapq.heappush(ready, entry(succ))
    return order + sorted(nodes - set(order))


def critical_path(db: Database, revision: str) -> Row:
    """Critical activities in logic order, grouped into linked segments, longest segment first.

    A sound programme gives one segment. Several segments mean that the critical activities are not
    linked to each other, so there is no single critical path to report. `is_continuous` says which.
    """
    _revision(db, revision)
    activities = _by_id(_activity_rows(db, revision))
    critical = {i: a for i, a in activities.items() if a["is_critical"]}
    links = _links(db, revision)
    succs, preds = _neighbours(links, critical)

    groups: list[list[str]] = []
    unseen = set(critical)
    while unseen:
        start = min(unseen)
        group = _reachable(start, succs, preds) | {start}
        unseen -= group
        groups.append(_logic_order(group, activities, succs, preds))
    groups.sort(key=lambda g: (-len(g), g[0]))

    broken = sum(
        1 for k in links
        if k["pred_id"] in critical and k["succ_id"] in critical and (_link_gap(k, activities) or 0) < 0
    )
    warnings = []
    if len(groups) > 1:
        warnings.append(
            f"The {len(critical)} critical activities form {len(groups)} separate segments. "
            "Do not report them as one critical path."
        )
    if broken:
        warnings.append(f"{broken} links between critical activities do not match the planned dates.")
    return {
        "revision_id": revision,
        "critical_activities": len(critical),
        "segment_count": len(groups),
        "is_continuous": len(groups) == 1,
        "broken_links": broken,
        "warnings": warnings,
        "segments": [
            {"segment": n, "length": len(g), "activities": [_brief(activities[i]) for i in g]}
            for n, g in enumerate(groups, start=1)
        ],
    }


def drivers_of(db: Database, activity_id: str, revision: str, max_levels: int = 3) -> Row:
    """Trace the predecessors that drive an activity, level by level.

    At each step the drivers are the predecessors with zero or negative float. If there are none, the
    predecessors with the least float are used. `logic_consistent` is false when the dates break the link,
    and then the predecessor does not explain the activity's dates.
    """
    _revision(db, revision)
    activities = _by_id(_activity_rows(db, revision))
    if activity_id not in activities:
        raise AnalysisError(
            f"Unknown activity '{activity_id}' in revision '{revision}'.", "Activity ids look like A0061."
        )
    if max_levels < 1:
        raise AnalysisError("max_levels must be at least 1.", "Use 3 for a normal trace.")

    incoming: dict[str, list[Row]] = defaultdict(list)
    for link in _links(db, revision):
        if link["pred_id"] in activities:
            incoming[link["succ_id"]].append(link)

    drivers: list[Row] = []
    seen, frontier = {activity_id}, [activity_id]
    for level in range(1, max_levels + 1):
        found: list[str] = []
        for node in frontier:
            candidates = [k for k in incoming[node] if k["pred_id"] not in seen]
            if not candidates:
                continue
            limit = max(0, min(_float_key(activities[k["pred_id"]]) for k in candidates))
            for link in candidates:
                pred = activities[link["pred_id"]]
                if _float_key(pred) > limit:
                    continue
                gap = _link_gap(link, activities)
                drivers.append(_brief(pred) | {
                    "driver_level": level,
                    "drives": node,
                    "link_type": link["link_type"],
                    "lag_days": link["lag_days"],
                    "gap_days": gap,
                    "logic_consistent": None if gap is None else gap >= 0,
                })
                found.append(link["pred_id"])
        seen.update(found)
        frontier = sorted(set(found))

    warnings = []
    broken = sum(d["logic_consistent"] is False for d in drivers)
    if broken:
        warnings.append(
            f"{broken} of {len(drivers)} driver links do not match the planned dates. "
            "Do not present them as the cause of a delay without other evidence."
        )
    return {
        "revision_id": revision,
        "activity": _brief(activities[activity_id]),
        "drivers": drivers,
        "warnings": warnings,
    }


# -- data quality ----------------------------------------------------------------------------


def _loops(links: list[Row]) -> list[list[str]]:
    """Groups of activities that depend on each other in a circle."""
    ids = {k["pred_id"] for k in links} | {k["succ_id"] for k in links}
    succs, preds = _neighbours(links, ids)
    # Trim nodes that cannot be in a loop, so the search below only runs on what is left.
    left = set(ids)
    while loose := {n for n in left if not (succs[n] & left) or not (preds[n] & left)}:
        left -= loose
    succs, preds = _neighbours(links, left)
    loops: list[list[str]] = []
    while left:
        start = min(left)
        loop = _reachable(start, succs) & _reachable(start, preds)
        if loop:
            loops.append(sorted(loop))
        left -= loop | {start}
    return loops


def _issue(check: str, severity: str, message: str, ids: Iterable[str], **extra: Any) -> Row:
    affected = sorted(set(ids))
    return {"check": check, "severity": severity, "message": message, "count": len(affected),
            "activity_ids": affected} | extra


def data_quality(db: Database, revision: str) -> Row:
    """Check a revision before analysis. Blocking issues make results wrong. Warnings limit them."""
    _revision(db, revision)
    rows, links = _activity_rows(db, revision), _links(db, revision)
    activities = _by_id(rows)
    known = set(activities)
    with_pred = {k["succ_id"] for k in links if k["pred_id"] in known}
    with_succ = {k["pred_id"] for k in links if k["succ_id"] in known}
    loops = _loops(links)
    broken = [k | {"gap_days": gap} for k in links if (gap := _link_gap(k, activities) or 0) < 0]
    unknown = [k for k in links if k["pred_id"] not in known or k["succ_id"] not in known]
    ids_seen = Counter(r["activity_id"] for r in rows)

    checks = [
        _issue("missing_dates", BLOCKING, "Start or finish date is missing or invalid.",
               (r["activity_id"] for r in rows
                if not _date(r["planned_start"]) or not _date(r["planned_finish"]))),
        _issue("duplicate_ids", BLOCKING, "The activity id appears more than once in the revision.",
               (i for i, n in ids_seen.items() if n > 1)),
        _issue("finish_before_start", BLOCKING, "The finish date is before the start date.",
               (r["activity_id"] for r in rows
                if (_days_between(r["planned_start"], r["planned_finish"]) or 0) < 0)),
        _issue("circular_logic", BLOCKING, "The activities depend on each other in a loop.",
               (i for loop in loops for i in loop), loops=loops),
        _issue("unknown_link_ends", WARNING, "A link points to an activity that is not in the revision.",
               (i for k in unknown for i in (k["pred_id"], k["succ_id"]) if i not in known), links=unknown),
        _issue("no_predecessor", WARNING, "No predecessor. This is normal only for the first activity.",
               known - with_pred),
        _issue("no_successor", WARNING, "No successor. This is normal only for the last activity.",
               known - with_succ),
        _issue("links_broken_by_dates", WARNING,
               "The planned dates break the logic link, so paths and drivers are not reliable. "
               "The ids are the successors.",
               (k["succ_id"] for k in broken), links=broken),
    ]
    issues = [c for c in checks if c["count"]]
    blocking = sum(i["severity"] == BLOCKING for i in issues)
    return {
        "revision_id": revision,
        "activities_checked": len(rows),
        "links_checked": len(links),
        "has_blocking_issues": blocking > 0,
        "blocking_checks_failed": blocking,
        "warning_checks_failed": len(issues) - blocking,
        "checks_run": [c["check"] for c in checks],
        "issues": issues,
    }


# -- lookahead -------------------------------------------------------------------------------


def lookahead(db: Database, revision: str, weeks: int = 4) -> Row:
    """Open activities that start or finish in the next N weeks, counted from the data date."""
    if not 1 <= weeks <= MAX_WEEKS:
        raise AnalysisError(f"weeks must be between 1 and {MAX_WEEKS}.", "Use 4 for a normal lookahead.")
    rev = _revision(db, revision)
    window_start = _date(rev["data_date"])
    if window_start is None:
        raise AnalysisError(f"Revision '{revision}' has no valid data date.", "Fix the revisions table.")
    window_end = window_start + timedelta(weeks=weeks)

    def inside(value: Any) -> bool:
        day = _date(value)
        return day is not None and window_start <= day <= window_end

    rows = []
    for activity in _by_id(_activity_rows(db, revision)).values():
        starts, finishes = inside(activity["planned_start"]), inside(activity["planned_finish"])
        if activity["status"] != COMPLETED and (starts or finishes):
            rows.append(_brief(activity) | {"starts_in_window": starts, "finishes_in_window": finishes})
    rows.sort(key=lambda r: (r["planned_start"] or "", r["planned_finish"] or "", r["activity_id"]))
    return {
        "revision_id": revision,
        "data_date": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "weeks": weeks,
        "summary": {
            "activities": len(rows),
            "starting": sum(r["starts_in_window"] for r in rows),
            "finishing": sum(r["finishes_in_window"] for r in rows),
            "critical": sum(r["is_critical"] for r in rows),
        },
        "activities": rows,
    }

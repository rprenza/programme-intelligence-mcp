"""Programme tools: revisions, comparison, critical path, activity detail, lookahead, data quality."""
from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from programme_mcp import analysis
from programme_mcp.auth import Role
from programme_mcp.gate import current_access
from programme_mcp.tools.common import (
    MAX_ROWS,
    MaxRows,
    Result,
    Revision,
    Services,
    add_tool,
    check_max_rows,
    cite,
    pick,
)

MAX_LINK_EXAMPLES = 5
CHANGE_ROWS = 10

_ID = ("revision_id", "activity_id", "name")
_FLOATS = ("base_float_days", "current_float_days")
_LIST_COLUMNS = {
    "slipped": (*_ID, "discipline", "zone", "level", "status", "base_finish", "current_finish", "slip_days",
                "current_float_days", "is_critical"),
    "became_critical": (*_ID, "status", *_FLOATS),
    "stopped_being_critical": (*_ID, "status", *_FLOATS),
    "float_erosion": (*_ID, "status", *_FLOATS, "float_drop_days"),
}
_PATH_COLUMNS = (*_ID, "planned_start", "planned_finish", "total_float_days", "status")


def register(mcp: MCPServer, services: Services) -> None:
    """Add the programme tools to the server."""
    db = services.db

    @add_tool(mcp, "List programme revisions")
    def list_revisions() -> Result:
        """List the programme revisions with their data dates. Call this first to get valid revision ids."""
        rows = analysis.list_revisions(db)
        return {"revisions": rows, "total_rows": len(rows), "truncated": False, "citations": []}

    @add_tool(mcp, "Compare two revisions")
    def compare_revisions(
        base: Annotated[str, Field(description="The older revision id.")] = "R01",
        current: Annotated[str, Field(description="The newer revision id.")] = "R02",
        min_slip_days: Annotated[int, Field(description="Smallest slip to list, in calendar days.")] = 1,
        discipline: Annotated[str | None, Field(description="For example Facade. Default: all.")] = None,
        zone: Annotated[str | None, Field(description="North, South or Core. Default: all.")] = None,
        include_completed: Annotated[
            bool, Field(description="Set to false for reports and early warnings: finished work is left out.")
        ] = True,
        max_rows: Annotated[int, Field(description="Slipped activities to list, 1 to 50.")] = MAX_ROWS,
        change_rows: Annotated[
            int, Field(description="Rows for each criticality and float list, 1 to 50. Raise it only if needed.")
        ] = CHANGE_ROWS,
    ) -> Result:
        """Compare two programme revisions. Use this for any question about slippage or delay.

        Returns the activities that finish later (largest slip first), the activities that became or stopped
        being critical, the activities that lost 5 days of float or more, and a summary. The summary counts
        every matching activity, even when the lists are cut short. Slips are in calendar days.
        """
        slip_limit, limit = check_max_rows(max_rows), check_max_rows(change_rows, "change_rows")
        full = analysis.compare_revisions(
            db, base, current, min_slip_days=min_slip_days, discipline=discipline, zone=zone,
            include_completed=include_completed,
        )
        result: Result = pick(full, "base", "current", "filters", "summary")
        caller = current_access().caller
        if caller is None or caller.role == Role.VIEWER:
            hint = "The viewer role gets the summary only. The activity lists need the planner role."
            return result | {"hint": hint, "citations": cite(full["summary"]["largest_slip_activity_ids"])}
        totals, cited, truncated = {}, [], False
        for name, columns in _LIST_COLUMNS.items():
            totals[name] = len(full[name])
            shown = full[name][: slip_limit if name == "slipped" else limit]
            result[name] = [pick(row, *columns) for row in shown]
            truncated |= len(shown) < totals[name]
            cited += [row["activity_id"] for row in result[name]]
        for name in ("added_activity_ids", "removed_activity_ids", "not_comparable_activity_ids"):
            totals[name] = len(full[name])
            result[name] = full[name][:limit]
            truncated |= totals[name] > limit
        result |= {"total_rows": totals, "truncated": truncated}
        if truncated:
            result["hint"] = (
                "Use the summary for totals. For other rows, filter by discipline, zone or min_slip_days. "
                "Raise change_rows for the criticality and float lists."
            )
        return result | {"citations": cite(cited)}

    @add_tool(mcp, "Get the critical path")
    def get_critical_path(revision: Revision = "R02", max_rows: MaxRows = MAX_ROWS) -> Result:
        """Get the critical activities of a revision in logic order, grouped into linked segments.

        Read `is_continuous` and `warnings` first. If `is_continuous` is false, the programme has no single
        critical path: say so, and do not present the segments as one path.
        """
        limit = check_max_rows(max_rows)
        full = analysis.critical_path(db, revision)
        segments, left = [], limit
        for segment in full["segments"]:
            if left == 0:
                break
            rows = [pick(a, *_PATH_COLUMNS) for a in segment["activities"][:left]]
            segments.append(segment | {"activities": rows})
            left -= len(rows)
        total = full["critical_activities"]
        result = full | {"segments": segments, "total_rows": total, "truncated": total > limit}
        if result["truncated"]:
            result["hint"] = "The longest segments come first. The counts cover all critical activities."
        return result | {"citations": cite(a["activity_id"] for s in segments for a in s["activities"])}

    @add_tool(mcp, "Explain an activity")
    def explain_activity(
        activity_id: Annotated[str, Field(description="Activity id, for example A0257.")],
        revision: Revision = "R02",
    ) -> Result:
        """Explain one activity: its details, its slip against the previous revision, the predecessors that
        drive it, and related text from the project documents.

        A driver explains the dates only if `gap_days` is 0. With a larger gap it finished too early to matter, and
        with a negative gap the link is broken. Document chunks are found by word
        similarity: read them before you use one as a cause. If there is no evidence of a cause, say so.
        """
        activity_id = activity_id.strip().upper()
        trace = analysis.drivers_of(db, activity_id, revision)
        activity = trace["activity"]
        hits = services.retriever.search(f"{activity['name']} {activity['discipline']}", k=3)
        documents = [{"chunk_id": c.chunk_id, "text": c.text, "score": round(s, 3)} for c, s in hits]
        ids = [activity_id]
        ids += [d["activity_id"] for d in trace["drivers"]] + [d["chunk_id"] for d in documents]
        return {
            "activity": activity,
            "change_since_previous_revision": analysis.activity_change(db, activity_id, revision),
            "drivers": trace["drivers"],
            "warnings": trace["warnings"],
            "related_documents": documents,
            "citations": cite(ids),
        }

    @add_tool(mcp, "Look ahead")
    def lookahead(
        revision: Revision = "R02",
        weeks: Annotated[int, Field(description="Number of weeks from the data date, 1 to 52.")] = 4,
        max_rows: MaxRows = MAX_ROWS,
    ) -> Result:
        """List the open activities that start or finish in the next N weeks.

        The window starts at the data date of the revision, not at today's date.
        """
        limit = check_max_rows(max_rows)
        full = analysis.lookahead(db, revision, weeks)
        rows, total = full["activities"][:limit], len(full["activities"])
        result = full | {"activities": rows, "total_rows": total, "truncated": total > limit}
        if result["truncated"]:
            result["hint"] = "Use fewer weeks to see every activity in a shorter window."
        return result | {"citations": cite(r["activity_id"] for r in rows)}

    @add_tool(mcp, "Check data quality")
    def check_data_quality(revision: Revision = "R02") -> Result:
        """Check a revision for data problems. Call this before you analyse or report on a revision.

        If `has_blocking_issues` is true, stop and tell the user. Warnings do not stop the analysis, but they
        limit what you can claim, so repeat them in your answer.
        """
        full = analysis.data_quality(db, revision)
        issues, cited, truncated = [], [], False
        for issue in full["issues"]:
            short = issue | {"activity_ids": issue["activity_ids"][:MAX_ROWS]}
            truncated |= issue["count"] > MAX_ROWS
            if "links" in issue:
                short["link_count"] = len(issue["links"])
                short["links"] = issue["links"][:MAX_LINK_EXAMPLES]
                truncated |= len(issue["links"]) > MAX_LINK_EXAMPLES
            if issue["check"] != "unknown_link_ends":  # those ids do not exist, so they cannot be cited
                cited += short["activity_ids"]
            issues.append(short)
        result = full | {"issues": issues, "total_rows": len(issues), "truncated": truncated}
        if truncated:
            result["hint"] = "`count` and `link_count` are the full totals. The ids and links are examples."
        return result | {"citations": cite(cited)}

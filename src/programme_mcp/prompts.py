"""Prompt templates that the client can offer to the user."""
from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

MONTHLY_REPORT = """Write the monthly programme update for the project manager. Compare {base} with {current}.

Follow these steps in order:
1. Call check_data_quality for {current}. If has_blocking_issues is true, stop and tell me what is wrong.
2. Call compare_revisions with base={base}, current={current}, max_rows=1 and change_rows=1. Use its
   summary for the totals.
3. Call compare_revisions again with include_completed=false, max_rows=5 and change_rows=1. These are
   the top 5 open slips.
4. Call explain_activity for each of those 5 activities.
5. Write the report.
6. Call verify_citations on the full draft. Fix every unverified citation. Compare each figure with the facts.

Report sections: headline, what changed, top 5 open slips (a table), causes, data limits, next actions.

Rules:
- Take every figure from a tool result. Do not calculate or estimate figures yourself.
- Cite every activity as [A0061] and every document as [file.md#1].
- Give a cause only if a document states it, or if a driver has gap_days 0. With a larger gap, the driver finished
  too early to set the date. With a negative gap, the link is broken. Otherwise write "cause not shown in the
  evidence".
- Repeat the data quality warnings in the data limits section.
- If a document and the programme disagree, show both and say so.
- Slips are in calendar days.
- Use plain, short sentences.
"""

EARLY_WARNING = """Draft an early warning notice for activity {activity_id} in revision {revision}.

Follow these steps in order:
1. Call explain_activity for {activity_id} in {revision}. If the activity is completed, stop and tell me: an
   early warning is about a future risk.
2. Call search_documents for "early warning" to read the project's rule.
3. Call search_documents for the likely cause of the delay.
4. Write the draft.
5. Call verify_citations on the full draft. Fix every unverified citation.

The first line must be: DRAFT FOR HUMAN REVIEW - NOT SENT

Sections: the matter, possible effect on time (with dates and float), evidence, proposed next step, open
questions.

Rules:
- Take every figure from a tool result, and cite it as [A0061] or [file.md#1].
- Say what is known and what is assumed. If the cause is not in the evidence, say so.
- Do not give legal advice. Do not state that the contract entitles anyone to time or money.
- Do not send the notice. A person must review it, approve it and send it.
"""


def register(mcp: MCPServer) -> None:
    """Add the prompts to the server."""

    @mcp.prompt(title="Monthly update report")
    def monthly_update_report(
        base: Annotated[str, Field(description="The older revision id.")] = "R01",
        current: Annotated[str, Field(description="The newer revision id.")] = "R02",
    ) -> str:
        """Write a cited monthly programme report for the project manager."""
        return MONTHLY_REPORT.format(base=base, current=current)

    @mcp.prompt(title="Early warning draft")
    def early_warning_draft(
        activity_id: Annotated[str, Field(description="The activity at risk, for example A0257.")],
        revision: Annotated[str, Field(description="Programme revision id.")] = "R02",
    ) -> str:
        """Draft an early warning notice for one activity. A person must review it before it is sent."""
        return EARLY_WARNING.format(activity_id=activity_id, revision=revision)

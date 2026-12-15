"""Tests for the MCP server. Every call goes through an MCP client, as a real client would do it."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import pytest
from mcp import Client, MCPError, StdioServerParameters, stdio_client
from schedule_copilot.db import DEFAULT_DB

from programme_mcp import analysis
from programme_mcp.auth import Role
from programme_mcp.config import Settings
from programme_mcp.server import create_server
from programme_mcp.tools import query
from programme_mcp.tools.documents import extract_citations

TOOLS = {
    "list_revisions", "get_schema", "compare_revisions", "get_critical_path", "explain_activity", "lookahead",
    "check_data_quality", "query_programme", "search_documents", "verify_citations",
}
GOLDEN = DEFAULT_DB.parents[1] / "eval" / "golden.jsonl"


@pytest.fixture(scope="module")
def server(audit_file):
    """The admin role, so that every tool can be tested. Roles have their own tests in test_security.py."""
    return create_server(Settings(stdio_role=Role.ADMIN, audit_path=audit_file))


def with_client(target, action):
    """Open a client, run one async action and return its result."""

    async def run():
        async with Client(target) as client:
            return await action(client)

    return asyncio.run(run())


def call(target, tool, **arguments):
    result = with_client(target, lambda c: c.call_tool(tool, arguments))
    assert not result.is_error, result.content
    return result.structured_content


# -- what the client sees --------------------------------------------------------------------


def test_client_sees_all_tools_with_descriptions(server):
    tools = with_client(server, lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    for tool in tools:
        assert len(tool.description) > 40
        assert tool.annotations.read_only_hint is True and tool.annotations.destructive_hint is False
        assert all(p.get("description") for p in tool.input_schema["properties"].values()), tool.name


def test_client_sees_resources_and_prompts(server):
    resources = with_client(server, lambda c: c.list_resources()).resources
    templates = with_client(server, lambda c: c.list_resource_templates()).resource_templates
    prompts = with_client(server, lambda c: c.list_prompts()).prompts
    assert [str(r.uri) for r in resources] == ["schema://programme"]
    assert [t.uri_template for t in templates] == ["docs://{name}"]
    assert {p.name for p in prompts} == {"monthly_update_report", "early_warning_draft"}


def test_stdio_server_works_end_to_end(audit_file):
    params = StdioServerParameters(command=sys.executable, args=["-m", "programme_mcp.server"],
                                   env={"AUDIT_LOG": str(audit_file)})

    async def action(client):
        tools = await client.list_tools()
        revisions = await client.call_tool("list_revisions", {})
        return {t.name for t in tools.tools}, revisions.structured_content

    names, revisions = with_client(stdio_client(params), action)
    assert names == TOOLS
    assert [(r["revision_id"], r["data_date"], r["activities"]) for r in revisions["revisions"]] == [
        ("R01", "2026-09-01", 291), ("R02", "2026-11-02", 291)]


# -- every tool ------------------------------------------------------------------------------

CALLS = [
    ("list_revisions", {}),
    ("get_schema", {}),
    ("compare_revisions", {}),
    ("get_critical_path", {}),
    ("explain_activity", {"activity_id": "A0257"}),
    ("lookahead", {}),
    ("check_data_quality", {}),
    ("query_programme", {"sql": "SELECT activity_id FROM activities"}),
    ("search_documents", {"query": "facade delay"}),
    ("verify_citations", {"text": "[A0257]"}),
]


@pytest.mark.parametrize(("tool", "arguments"), CALLS, ids=[c[0] for c in CALLS])
def test_every_tool_is_fast_repeatable_and_lists_citations(server, tool, arguments):
    async def twice(client):
        start = time.perf_counter()
        first = await client.call_tool(tool, arguments)
        elapsed = time.perf_counter() - start
        return first, elapsed, await client.call_tool(tool, arguments)

    first, elapsed, second = with_client(server, twice)
    assert first.structured_content == second.structured_content
    assert isinstance(first.structured_content["citations"], list)
    assert elapsed < 0.5


@pytest.mark.parametrize(("tool", "arguments"), [
    ("compare_revisions", {"base": "R99"}),
    ("compare_revisions", {"max_rows": 0}),
    ("compare_revisions", {"change_rows": 51}),
    ("get_critical_path", {"revision": "R99"}),
    ("explain_activity", {"activity_id": "A9999"}),
    ("lookahead", {"weeks": 0}),
    ("check_data_quality", {"revision": ""}),
    ("query_programme", {"sql": "SELECT nope FROM activities"}),
    ("search_documents", {"query": "  "}),
    ("search_documents", {"query": "facade", "k": 99}),
    ("verify_citations", {"text": "x" * 50_001}),
])
def test_bad_input_returns_an_error_with_a_hint(server, tool, arguments):
    result = call(server, tool, **arguments)
    assert result["error"] and result["hint"]
    assert "Traceback" not in json.dumps(result)


# -- programme tools -------------------------------------------------------------------------


def test_compare_caps_rows_but_counts_everything(server):
    result = call(server, "compare_revisions")
    assert len(result["slipped"]) == 50 and len(result["became_critical"]) == 10
    assert result["total_rows"]["slipped"] == result["summary"]["slipped"] == 185
    assert result["truncated"] is True and "Filter" in result["hint"].title()
    assert all(f"[{r['activity_id']}]" in result["citations"] for r in result["slipped"])


def test_default_compare_stays_small(server):
    """A large reply costs the client credits on every call."""
    assert len(json.dumps(call(server, "compare_revisions"))) < 25_000


def test_facade_question_is_answered_in_one_call(server):
    result = call(server, "compare_revisions", discipline="Facade")
    assert len(result["slipped"]) == result["total_rows"]["slipped"] == 33


def test_compare_can_leave_out_completed_work(server):
    result = call(server, "compare_revisions", include_completed=False, max_rows=5)
    assert [r["activity_id"] for r in result["slipped"]][:2] == ["A0257", "A0288"]
    assert result["summary"]["slipped_by_status"] == {"In progress": 6, "Not started": 133}


def test_critical_path_cap_keeps_the_warnings(server):
    result = call(server, "get_critical_path", max_rows=15)
    assert sum(len(s["activities"]) for s in result["segments"]) == 15
    assert result["total_rows"] == 177 and result["truncated"] is True
    assert result["is_continuous"] is False and result["warnings"]


def test_explain_activity_combines_programme_and_documents(server):
    result = call(server, "explain_activity", activity_id=" a0257 ")
    assert result["change_since_previous_revision"]["slip_days"] == 21
    assert [d["driver_level"] for d in result["drivers"]] == [1, 2, 3]
    assert "progress_report_nov.md#3" in [d["chunk_id"] for d in result["related_documents"]]
    assert result["citations"][0] == "[A0257]"


def test_explain_activity_in_the_first_revision_has_no_change(server):
    assert call(server, "explain_activity", activity_id="A0257", revision="R01")[
        "change_since_previous_revision"] is None


def test_lookahead_cap(server):
    result = call(server, "lookahead", weeks=52, max_rows=3)
    assert len(result["activities"]) == 3 and result["truncated"] is True


def test_data_quality_shows_examples_and_full_counts(server):
    result = call(server, "check_data_quality")
    broken = next(i for i in result["issues"] if i["check"] == "links_broken_by_dates")
    assert broken["link_count"] == 244 and len(broken["links"]) == 5 and len(broken["activity_ids"]) == 50
    assert result["has_blocking_issues"] is False


def test_data_quality_never_cites_ids_that_do_not_exist(broken_db):
    path = Path(broken_db.run("PRAGMA database_list").rows[0][2])
    broken_server = create_server(Settings(db_path=path, audit_path=path.with_name("audit.jsonl")))
    result = call(broken_server, "check_data_quality", revision="T1")
    assert result["has_blocking_issues"] is True
    assert "[A9999]" not in result["citations"] and "[A0002]" in result["citations"]


# -- SQL -------------------------------------------------------------------------------------


@pytest.mark.parametrize("sql", [
    "DELETE FROM activities",
    "DROP TABLE activities",
    "UPDATE activities SET name = 'x'",
    "INSERT INTO wbs VALUES ('x', 'y')",
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE activities",
    "PRAGMA table_info(activities)",
    "ATTACH 'other.db' AS other",
    "SELECT * FROM sqlite_master",
    "WITH sqlite_master AS (SELECT 1) SELECT name FROM main.sqlite_master",  # gap in guardrails.validate
    "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT COUNT(*) FROM t",
    "SELECT load_extension('x')",
    "SELECT length(randomblob(900000000))",
    "SELECT 'unclosed",
    "SELECT " + "(" * 900 + "1" + ")" * 900,
    "SELECT " + "+".join("1" * 1_900),
    "SELECT '" + "x" * 5_000 + "'",
    "",
])
def test_unsafe_or_broken_sql_is_refused(server, sql):
    result = call(server, "query_programme", sql=sql)
    assert result["error"] and result["hint"] and "rows" not in result


@pytest.mark.parametrize("sql", [
    "SELECT activity_id FROM activities LIMIT 100000",
    "SELECT activity_id FROM activities UNION ALL SELECT activity_id FROM activities",
])
def test_row_cap_cannot_be_avoided(server, sql):
    result = call(server, "query_programme", sql=sql)
    assert len(result["rows"]) == 50 and result["truncated"] is True


def test_slow_query_is_stopped():
    sql = "SELECT COUNT(*) FROM activities a, activities b, activities c, activities d"
    start = time.perf_counter()
    with pytest.raises(analysis.AnalysisError, match="too long"):
        query.run_guarded(DEFAULT_DB, sql, time_limit_s=0.1)
    assert time.perf_counter() - start < 1


def test_valid_sql_is_not_blocked(db):
    """Every gold query from the schedule-copilot evaluation gives the same rows through the stricter runner."""
    golden = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
    queries = [v for item in golden for k, v in item.items() if "sql" in k.lower() and isinstance(v, str)
               and v.lstrip().upper().startswith(("SELECT", "WITH"))]
    assert len(queries) == 22
    for sql in queries:
        assert query.run_guarded(DEFAULT_DB, sql)[2] == db.run(sql).rows[:51], sql


def test_sql_results_are_citable_and_json_safe(server):
    result = call(server, "query_programme", sql="SELECT activity_id, x'00ff' AS b FROM activities LIMIT 1")
    assert result["citations"] == ["[A0001]"] and result["rows"] == [["A0001", "00ff"]]


# -- documents and citations -----------------------------------------------------------------


def test_search_finds_the_cause_of_the_facade_delay(server):
    result = call(server, "search_documents", query="facade delay")
    assert "progress_report_nov.md#1" in [r["chunk_id"] for r in result["results"]]


def test_search_without_a_match_does_not_invent_one(server):
    result = call(server, "search_documents", query="zebra")
    assert result["results"] == [] and "Do not guess" in result["hint"]


def test_extract_citations_handles_groups_and_ignores_other_brackets():
    text = "Late [A0061, A0070; A0061]. See [progress_report_nov.md#1](x) [DRAFT] [see note] [A12] [notes.md]"
    assert extract_citations(text) == ["A0061", "A0070", "progress_report_nov.md#1", "A12", "notes.md"]


def test_verify_citations_splits_real_and_invented(server):
    text = "[A0061] [A9999] [progress_report_nov.md#1] [progress_report_nov.md#99]"
    result = call(server, "verify_citations", text=text)
    assert result["unverified"] == ["[A9999]", "[progress_report_nov.md#99]"]
    assert result["citations"] == ["[A0061]", "[progress_report_nov.md#1]"]
    assert result["all_verified"] is False
    facts = {f["revision_id"]: f["planned_finish"] for f in result["verified"][0]["facts"]}
    assert facts == {"R01": "2026-06-18", "R02": "2026-07-09"}


def test_text_without_citations_is_not_reported_as_verified(server):
    result = call(server, "verify_citations", text="The facade is 21 days late.")
    assert result["all_verified"] is False and "No citations" in result["hint"]


# -- resources and prompts -------------------------------------------------------------------


def test_resources_can_be_read(server):
    schema = with_client(server, lambda c: c.read_resource("schema://programme"))
    document = with_client(server, lambda c: c.read_resource("docs://contract_notes.md"))
    assert "activities(" in schema.contents[0].text
    assert "Early warnings" in document.contents[0].text


@pytest.mark.parametrize("uri", ["docs://nope.md", "docs://../generate_data.py", "docs://..%2Fgenerate_data.py"])
def test_only_project_documents_can_be_read(server, uri):
    async def action(client):
        with pytest.raises(MCPError, match="Unknown"):
            await client.read_resource(uri)

    with_client(server, action)


def test_monthly_report_prompt_gives_the_steps_in_order(server):
    result = with_client(server, lambda c: c.get_prompt("monthly_update_report", {}))
    text = result.messages[0].content.text
    steps = ["check_data_quality", "compare_revisions", "explain_activity", "verify_citations"]
    positions = [text.index(s) for s in steps]
    assert positions == sorted(positions) and "{" not in text


def test_early_warning_prompt_is_marked_as_a_draft(server):
    result = with_client(server, lambda c: c.get_prompt("early_warning_draft", {"activity_id": "A0257"}))
    text = result.messages[0].content.text
    assert "DRAFT FOR HUMAN REVIEW" in text and "A0257" in text and "Do not send" in text


# -- settings --------------------------------------------------------------------------------


def test_settings_come_from_the_environment(tmp_path):
    settings = Settings.from_env({"PROGRAMME_DB": str(tmp_path / "x.db"), "PROGRAMME_DOCS": ""})
    assert settings.db_path == tmp_path / "x.db" and settings.docs_dir == Settings().docs_dir
    with pytest.raises(FileNotFoundError, match="x.db"):
        create_server(settings)

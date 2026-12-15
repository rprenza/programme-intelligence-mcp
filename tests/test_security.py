"""Tests for tokens, roles, the rate limit and the audit log.

The HTTP tests start the real server on a local port and use a real MCP client.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
import time
from pathlib import Path

import httpx2
import pytest
import uvicorn
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

from programme_mcp import server as server_module
from programme_mcp.audit import AuditLog, count_rows
from programme_mcp.auth import TOOLS_BY_ROLE, BearerAuth, Caller, ConfigError, RateLimiter, Role, denial, parse_tokens
from programme_mcp.config import Settings
from programme_mcp.gate import Gate
from programme_mcp.server import create_http_app, create_server, main

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from summarise_audit import read_entries, summary_table  # noqa: E402

TOKENS = {role: f"test-{role}-token-0123456789" for role in Role}
ALL_TOOLS = TOOLS_BY_ROLE[Role.ADMIN]
ARGUMENTS = {
    "explain_activity": {"activity_id": "A0257"},
    "query_programme": {"sql": "SELECT activity_id FROM activities LIMIT 1"},
    "search_documents": {"query": "facade delay"},
    "verify_citations": {"text": "[A0257]"},
}
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "raw", "version": "1"}}}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


class Running:
    """A live HTTP server with its audit log."""

    def __init__(self, url: str, log: Path) -> None:
        self.url, self.log = url, log

    def entries(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def run(self, role: Role, action, mode: str = "auto"):
        """Open an MCP client with the token of this role and run one async action."""

        async def go():
            headers = {"Authorization": f"Bearer {TOKENS[role]}"}
            async with httpx2.AsyncClient(headers=headers) as http:
                transport = streamable_http_client(f"{self.url}/mcp", http_client=http)
                async with Client(transport, mode=mode) as client:
                    return await action(client)

        return asyncio.run(go())

    def call(self, role: Role, tool: str, mode: str = "auto", **arguments):
        return self.run(role, lambda c: c.call_tool(tool, arguments), mode).structured_content


@pytest.fixture(scope="module")
def start(tmp_path_factory):
    """Start servers on free ports, and stop them at the end."""
    running = []

    def begin(**options) -> Running:
        log = tmp_path_factory.mktemp("http") / "audit.jsonl"
        settings = Settings(audit_path=log, tokens={t: r for r, t in TOKENS.items()}, **options)
        server = uvicorn.Server(uvicorn.Config(create_http_app(settings), port=0, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        running.append((server, thread))
        return Running(f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}", log)

    yield begin
    for server, thread in running:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def live(start) -> Running:
    return start(calls_per_minute=1_000)


# -- tokens over HTTP ------------------------------------------------------------------------


@pytest.mark.parametrize("header", [
    None,
    "",
    "Bearer",
    "Bearer wrong-token-0123456789",
    f"Basic {TOKENS[Role.ADMIN]}",
    TOKENS[Role.ADMIN],
    f"Bearer {TOKENS[Role.ADMIN]}x",
    f"Bearer {TOKENS[Role.ADMIN][:-1]}",
])
def test_bad_tokens_are_refused(live, header):
    headers = HEADERS | ({"Authorization": header} if header is not None else {})
    response = httpx2.post(f"{live.url}/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert TOKENS[Role.ADMIN] not in response.text


def test_token_in_the_url_is_refused(live):
    response = httpx2.post(f"{live.url}/mcp?token={TOKENS[Role.ADMIN]}", json=INITIALIZE, headers=HEADERS)
    assert response.status_code == 401


def test_two_authorization_headers_are_refused(live):
    headers = [*HEADERS.items(), ("Authorization", f"Bearer {TOKENS[Role.VIEWER]}"),
               ("Authorization", f"Bearer {TOKENS[Role.ADMIN]}")]
    assert httpx2.post(f"{live.url}/mcp", json=INITIALIZE, headers=headers).status_code == 401


def test_health_is_public_and_shows_no_data(live):
    response = httpx2.get(f"{live.url}/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    assert httpx2.get(f"{live.url}/other").status_code == 401


def test_unknown_host_names_are_refused_until_allowed(live, start):
    headers = HEADERS | {"Authorization": f"Bearer {TOKENS[Role.VIEWER]}", "Host": "my-tunnel.example.com"}
    assert httpx2.post(f"{live.url}/mcp", json=INITIALIZE, headers=headers).status_code == 421
    allowed = start(allowed_hosts=("my-tunnel.example.com",))
    assert httpx2.post(f"{allowed.url}/mcp", json=INITIALIZE, headers=headers).status_code == 200


# -- roles -----------------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["auto", "legacy"])  # the new and the older MCP protocol
@pytest.mark.parametrize("role", list(Role))
def test_each_role_can_use_only_its_tools(live, role, mode):
    async def try_all(client):
        return {t: (await client.call_tool(t, ARGUMENTS.get(t, {}))).structured_content for t in sorted(ALL_TOOLS)}

    for tool, result in live.run(role, try_all, mode).items():
        if tool in TOOLS_BY_ROLE[role]:
            assert "error" not in result, tool
        else:
            assert result["error"] == f"Tool '{tool}' is not permitted for role '{role}'."
            assert set(result) == {"error", "hint"}


def test_role_tables_match_the_plan():
    assert TOOLS_BY_ROLE[Role.VIEWER] == {"list_revisions", "compare_revisions", "lookahead"}
    assert TOOLS_BY_ROLE[Role.ADMIN] - TOOLS_BY_ROLE[Role.PLANNER] == {"query_programme"}


def test_viewer_gets_the_comparison_summary_without_activity_lists(live):
    viewer, planner = live.call(Role.VIEWER, "compare_revisions"), live.call(Role.PLANNER, "compare_revisions")
    assert viewer["summary"] == planner["summary"]
    assert "slipped" in planner and "slipped" not in viewer and "float_erosion" not in viewer


def test_viewer_cannot_go_around_the_rules_with_resources_or_prompts(live):
    async def read(client):
        for action in (client.read_resource("docs://contract_notes.md"), client.read_resource("schema://programme"),
                       client.get_prompt("monthly_update_report", {})):
            with pytest.raises(MCPError, match="not permitted for role 'viewer'"):
                await action

    live.run(Role.VIEWER, read)


def test_planner_can_use_resources_and_prompts(live):
    async def read(client):
        document = await client.read_resource("docs://contract_notes.md")
        prompt = await client.get_prompt("early_warning_draft", {"activity_id": "A0257"})
        return document.contents[0].text, prompt.messages[0].content.text

    document, prompt = live.run(Role.PLANNER, read)
    assert "Early warnings" in document and "A0257" in prompt


def test_parallel_callers_keep_their_own_role(live):
    """Requests that run at the same time must not share a role."""
    async def many():
        async def one(role):
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {TOKENS[role]}"}) as http,
                Client(streamable_http_client(f"{live.url}/mcp", http_client=http)) as client,
            ):
                result = await client.call_tool("query_programme", ARGUMENTS["query_programme"])
                return role, "rows" in result.structured_content

        return await asyncio.gather(*(one(r) for r in [Role.ADMIN, Role.VIEWER, Role.PLANNER] * 5))

    assert all(worked == (role == Role.ADMIN) for role, worked in asyncio.run(many()))


@pytest.mark.parametrize(("role", "allowed"), [(Role.PLANNER, False), (Role.ADMIN, True)])
def test_stdio_role_comes_from_the_settings(role, allowed, tmp_path):
    async def go():
        async with Client(create_server(Settings(stdio_role=role, audit_path=tmp_path / "a.jsonl"))) as client:
            return (await client.call_tool("query_programme", ARGUMENTS["query_programme"])).structured_content

    assert ("rows" in asyncio.run(go())) is allowed


def test_no_caller_means_no_access(tmp_path):
    """If the HTTP layer ever failed to set a caller, every call must be refused."""
    async def go():
        async with Client(create_server(Settings(audit_path=tmp_path / "a.jsonl"), http=True)) as client:
            try:
                await client.read_resource("schema://programme")
                pytest.fail("the resource was readable")
            except MCPError as exc:
                assert "no role" in str(exc)
            return (await client.call_tool("list_revisions", {})).structured_content

    assert "no role" in asyncio.run(go())["error"]
    assert denial(None, "list_revisions")


# -- rate limit ------------------------------------------------------------------------------


def test_rate_limiter_uses_a_sliding_window():
    now = [0.0]
    limiter = RateLimiter(2, clock=lambda: now[0])
    assert [limiter.wait_time("a"), limiter.wait_time("a")] == [0, 0]
    now[0] = 20
    assert limiter.wait_time("a") == 40
    assert limiter.wait_time("b") == 0  # another token is not affected
    now[0] = 60
    assert limiter.wait_time("a") == 0


def test_rate_limit_over_http_is_per_token(start):
    limited = start(calls_per_minute=2)

    async def three(client):
        return [(await client.call_tool("list_revisions", {})).structured_content for _ in range(3)]

    first, second, third = limited.run(Role.VIEWER, three)
    assert "revisions" in first and "revisions" in second
    assert "Rate limit" in third["error"] and "Wait" in third["hint"]
    assert "revisions" in limited.call(Role.PLANNER, "list_revisions")
    assert [e["status"] for e in limited.entries()] == ["ok", "ok", "rate_limited", "ok"]


# -- audit log -------------------------------------------------------------------------------


def test_every_call_is_logged_with_its_outcome(start):
    server = start()
    server.call(Role.ADMIN, "query_programme", sql="SELECT activity_id FROM activities LIMIT 3")
    server.call(Role.VIEWER, "query_programme", sql="SELECT 1")
    server.call(Role.PLANNER, "compare_revisions", base="R99")
    server.run(Role.PLANNER, lambda c: c.call_tool("lookahead", {"weeks": "many"}))
    server.run(Role.PLANNER, lambda c: c.call_tool("no_such_tool", {}))
    server.run(Role.PLANNER, lambda c: c.read_resource("docs://contract_notes.md"))
    log = server.entries()
    assert [(e["role"], e["tool"], e["status"], e["rows"]) for e in log] == [
        ("admin", "query_programme", "ok", 3),
        ("viewer", "query_programme", "denied", 0),
        ("planner", "compare_revisions", "error", 0),
        ("planner", "lookahead", "error", 0),
        ("planner", "no_such_tool", "denied", 0),
        ("planner", "resource:docs://contract_notes.md", "ok", 0),
    ]
    assert log[0]["arguments"] == {"sql": "SELECT activity_id FROM activities LIMIT 3"}
    assert log[0]["reply_chars"] > 0 and log[0]["duration_ms"] > 0 and log[0]["timestamp"].endswith("+00:00")


def test_tokens_never_reach_any_log(start, capfd, caplog):
    caplog.set_level("DEBUG")
    server = start()
    for role in Role:
        server.call(role, "search_documents", query=f"my token is {TOKENS[role]}")
    server.run(Role.PLANNER, lambda c: c.call_tool(TOKENS[Role.ADMIN], {TOKENS[Role.ADMIN]: ["x", TOKENS[Role.ADMIN]]}))
    httpx2.post(f"{server.url}/mcp", headers=HEADERS | {"Authorization": f"Bearer {TOKENS[Role.ADMIN]}x"})
    captured = capfd.readouterr()
    client_loggers = ("httpx", "httpcore", "mcp.client")  # the test client runs in the same process
    records = [r for r in caplog.records if not r.name.startswith(client_loggers)]
    assert any(r.name.startswith("mcp.server") and "[redacted]" in r.getMessage() for r in records)
    ours = "\n".join(r.getMessage() for r in records)
    written = server.log.read_text(encoding="utf-8") + captured.out + captured.err + ours
    assert "[redacted]" in written
    assert not [role for role, token in TOKENS.items() if token in written]


def test_tokens_are_removed_from_logged_exceptions(start, caplog):
    start()
    try:
        raise ValueError(f"bad value {TOKENS[Role.ADMIN]}")
    except ValueError:
        logging.getLogger("any.library").exception("crash")
    logging.getLogger("any.library").warning("bad call %d", TOKENS[Role.ADMIN])
    assert "bad call" in caplog.text
    assert "crash" in caplog.text and "[redacted]" in caplog.text and TOKENS[Role.ADMIN] not in caplog.text


def test_audit_shortens_long_text_after_removing_tokens(tmp_path):
    token = TOKENS[Role.ADMIN]
    log = AuditLog(tmp_path / "deep" / "audit.jsonl", secrets=[token])
    log.write(role="admin", tool="t", arguments={"text": "x" * 290 + token + "y" * 500}, status="ok", duration_ms=1.26)
    text = (tmp_path / "deep" / "audit.jsonl").read_text(encoding="utf-8")
    assert "more characters" in text and token[:8] not in text and len(text) < 700
    assert json.loads(text)["duration_ms"] == 1.3


def test_a_failed_audit_write_does_not_stop_the_server(tmp_path, capsys):
    (tmp_path / "file").write_text("x")
    AuditLog(tmp_path / "file" / "audit.jsonl").write(role="r", tool="t", arguments={}, status="ok", duration_ms=1)
    assert "Audit log not written" in capsys.readouterr().err


def test_count_rows_for_segments_and_unknown_tools():
    assert count_rows("get_critical_path", {"segments": [{"activities": [1, 2]}, {"activities": [3]}]}) == 3
    assert count_rows("get_schema", {"schema": "x"}) == 0


def test_summary_table_counts_and_averages():
    lines = [
        '{"tool": "a", "status": "ok", "duration_ms": 10, "rows": 2, "reply_chars": 100}',
        '{"tool": "a", "status": "ok", "duration_ms": 20, "rows": 4, "reply_chars": 300}',
        '{"tool": "a", "status": "error", "duration_ms": 999}',
        '{"tool": "b", "status": "denied", "duration_ms": 1}',
        "not json", "[]", "",
    ]
    entries, bad = read_entries(lines)
    table = summary_table(entries).splitlines()
    assert bad == 2
    assert table[2] == "| a | 3 | 2 | 1 | 0 | 15.0 | 3.0 | 200.0 |"
    assert table[3] == "| b | 1 | 0 | 0 | 1 | - | - | - |"
    assert table[4].startswith("| Total | 4 | 2 | 1 | 1 |")


# -- settings and start-up -------------------------------------------------------------------


def test_tokens_are_read_from_both_variables():
    tokens = parse_tokens(TOKENS[Role.PLANNER], f"viewer={TOKENS[Role.VIEWER]}, ADMIN = {TOKENS[Role.ADMIN]}==")
    assert tokens == {TOKENS[Role.PLANNER]: Role.PLANNER, TOKENS[Role.VIEWER]: Role.VIEWER,
                      TOKENS[Role.ADMIN] + "==": Role.ADMIN}


@pytest.mark.parametrize(("token", "role_tokens"), [
    ("short", ""),
    ("has spaces in the token value", ""),
    ("", "admin"),
    ("", "owner=secret-value-0123456789"),
    ("", "secret-value-0123456789=admin"),
    ("same-secret-value-0123456789", "admin=same-secret-value-0123456789"),
])
def test_bad_token_settings_fail_without_showing_the_value(token, role_tokens):
    with pytest.raises(ConfigError) as err:
        parse_tokens(token, role_tokens)
    assert "secret-value" not in str(err.value) and "has spaces" not in str(err.value)


@pytest.mark.parametrize("env", [
    {"LOG_LEVEL": "LOUD"}, {"MCP_CALLS_PER_MINUTE": "0"}, {"MCP_CALLS_PER_MINUTE": "many"},
    {"MCP_STDIO_ROLE": "owner"}, {"MCP_ALLOWED_HOSTS": "https://example.com"},
])
def test_bad_settings_are_refused(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)


def test_settings_do_not_show_tokens():
    settings = Settings.from_env({"MCP_TOKEN": TOKENS[Role.PLANNER], "MCP_ALLOWED_HOSTS": "a.example, b.example"})
    assert TOKENS[Role.PLANNER] not in repr(settings)
    assert settings.allowed_hosts == ("a.example", "b.example")


def test_http_mode_does_not_start_without_a_token(monkeypatch):
    monkeypatch.setattr(server_module, "load_dotenv", lambda _path: None)
    for name in ("MCP_TOKEN", "MCP_ROLE_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit, match="HTTP mode needs a token"):
        main(["--http"])
    with pytest.raises(ConfigError):
        BearerAuth(None, {})


def test_http_mode_takes_host_and_port_from_arguments_or_environment(monkeypatch):
    seen = []
    monkeypatch.setattr(server_module, "load_dotenv", lambda _path: None)
    monkeypatch.setattr(server_module.uvicorn, "run", lambda _app, **kw: seen.append((kw["host"], kw["port"])))
    monkeypatch.setenv("MCP_TOKEN", TOKENS[Role.PLANNER])
    monkeypatch.setenv("PORT", "9000")
    main(["--http"])
    main(["--http", "--host", "0.0.0.0", "--port", "8765"])
    assert seen == [("127.0.0.1", 9000), ("0.0.0.0", 8765)]


def test_gate_ignores_other_methods(tmp_path):
    """Listing tools needs no role check: every role sees the full list (PLAN.md, section 3)."""
    async def go():
        async with Client(create_server(Settings(stdio_role=Role.VIEWER, audit_path=tmp_path / "a.jsonl"))) as client:
            return {t.name for t in (await client.list_tools()).tools}

    assert asyncio.run(go()) == ALL_TOOLS
    assert not (tmp_path / "a.jsonl").exists()
    assert Gate(AuditLog(tmp_path / "a"), RateLimiter(1), Caller(Role.VIEWER))

"""Who may call what: bearer tokens, roles and a rate limit.

Over HTTP, every request needs a token, and the token decides the role. Over stdio there is no token, because the
client starts the server itself. The role then comes from MCP_STDIO_ROLE.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

MIN_TOKEN_CHARS = 20
CALLER_KEY = "programme_mcp.caller"  # where the HTTP layer leaves the caller for the MCP layer
PUBLIC_PATHS = frozenset({"/health"})

_TOKEN = re.compile(r"[A-Za-z0-9\-._~+/]+=*")  # the characters that a bearer token may use
_WINDOW_S = 60.0


class ConfigError(ValueError):
    """The server settings are wrong. The message never contains a token."""


class Role(StrEnum):
    VIEWER = "viewer"
    PLANNER = "planner"
    ADMIN = "admin"


_VIEWER_TOOLS = frozenset({"list_revisions", "compare_revisions", "lookahead"})
_PLANNER_TOOLS = _VIEWER_TOOLS | {
    "get_schema", "get_critical_path", "explain_activity", "check_data_quality", "search_documents", "verify_citations",
}
TOOLS_BY_ROLE: Mapping[Role, frozenset[str]] = {
    Role.VIEWER: _VIEWER_TOOLS,
    Role.PLANNER: _PLANNER_TOOLS,
    Role.ADMIN: _PLANNER_TOOLS | {"query_programme"},
}
READER_ROLES = frozenset({Role.PLANNER, Role.ADMIN})  # may use resources and prompts


@dataclass(frozen=True)
class Caller:
    """The role behind a request. `key` separates callers for the rate limit. It is a hash, not the token."""

    role: Role
    key: str = "stdio"


def parse_role(text: str) -> Role:
    try:
        return Role(text.strip().lower())
    except ValueError:
        raise ConfigError(f"Unknown role '{text.strip()}'. Use one of: {', '.join(Role)}.") from None


def parse_tokens(token: str, role_tokens: str) -> dict[str, Role]:
    """Read MCP_TOKEN (planner) and MCP_ROLE_TOKENS ('viewer=abc,admin=xyz') into {token: role}."""
    pairs = [("MCP_TOKEN", Role.PLANNER, token.strip())] if token.strip() else []
    for number, entry in enumerate((e.strip() for e in role_tokens.split(",") if e.strip()), start=1):
        role, separator, value = entry.partition("=")
        if not separator:
            raise ConfigError(f"MCP_ROLE_TOKENS entry {number} is not in the form role=token.")
        if role.strip().lower() not in set(Role):  # do not echo it: it may be a token in the wrong place
            raise ConfigError(f"MCP_ROLE_TOKENS entry {number} has an unknown role. Use: {', '.join(Role)}.")
        pairs.append((f"MCP_ROLE_TOKENS entry {number}", parse_role(role), value.strip()))

    tokens: dict[str, Role] = {}
    for source, role, value in pairs:
        if len(value) < MIN_TOKEN_CHARS or not _TOKEN.fullmatch(value):
            raise ConfigError(
                f"{source}: the token must have at least {MIN_TOKEN_CHARS} characters, and only letters, digits "
                "and -._~+/ are allowed."
            )
        if tokens.setdefault(value, role) != role:
            raise ConfigError(f"{source}: the same token is used for two roles.")
    return tokens


def denial(caller: Caller | None, tool: str) -> str | None:
    """Why this caller may not use the tool, or None if it is allowed. No caller means no access."""
    if caller is None:
        return "Not permitted: the request has no role."
    if tool in TOOLS_BY_ROLE[caller.role]:
        return None
    return f"Tool '{tool}' is not permitted for role '{caller.role}'."


class RateLimiter:
    """At most `per_minute` calls in any 60 seconds for each key. Kept in memory, per server process."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self._clock = clock
        self._calls: dict[str, deque[float]] = defaultdict(deque)

    def wait_time(self, key: str) -> int:
        """Count one call. Returns 0 if it is allowed, or the number of seconds to wait."""
        now, calls = self._clock(), self._calls[key]
        while calls and now - calls[0] >= _WINDOW_S:
            calls.popleft()
        if len(calls) >= self.per_minute:
            return max(1, round(_WINDOW_S - (now - calls[0])))
        calls.append(now)
        return 0


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class BearerAuth:
    """ASGI middleware: refuse any HTTP request without a valid `Authorization: Bearer <token>` header."""

    def __init__(self, app: ASGIApp, tokens: Mapping[str, Role]) -> None:
        if not tokens:
            raise ConfigError("HTTP mode needs a token. Set MCP_TOKEN or MCP_ROLE_TOKENS.")
        self._app = app
        self._callers = [(_digest(t), Caller(role, _digest(t).hex())) for t, role in tokens.items()]

    def _caller(self, scope: Scope) -> Caller | None:
        values = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
        if len(values) != 1:
            return None
        scheme, _, token = values[0].decode("latin-1").partition(" ")
        if scheme.lower() != "bearer":
            return None
        given, found = _digest(token.strip()), None
        for digest, caller in self._callers:  # check every token, so timing says nothing about which one is close
            if hmac.compare_digest(given, digest):
                found = caller
        return found

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or (scope["type"] == "http" and scope["path"] in PUBLIC_PATHS):
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            return  # no websockets
        caller = self._caller(scope)
        if caller is None:
            response = JSONResponse({"error": "Missing or invalid bearer token."}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            await response(scope, receive, send)
            return
        await self._app({**scope, CALLER_KEY: caller}, receive, send)

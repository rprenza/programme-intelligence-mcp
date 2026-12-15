"""The gate: MCP middleware that every request passes through.

It finds the caller, checks the role and the rate limit, and writes the audit line. It covers tools, resources and
prompts, so nothing can be read around the tool rules. A refused tool call gets a readable error result.
"""
from __future__ import annotations

import json
import time
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from mcp import MCPError
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.types import INVALID_REQUEST

from programme_mcp.audit import AuditLog, count_rows
from programme_mcp.auth import CALLER_KEY, READER_ROLES, Caller, RateLimiter, denial


@dataclass(frozen=True)
class Access:
    """The decision for the current request. The default is no access."""

    caller: Caller | None = None
    status: str = "denied"
    reason: str | None = "Not permitted: the request has no role."
    hint: str = ""


_access: ContextVar[Access] = ContextVar("programme_mcp_access", default=Access())  # noqa: B039 - immutable


def current_access() -> Access:
    """The decision for the request that is running now."""
    return _access.get()


class Gate:
    """MCP middleware. `stdio_caller` is set only when the server runs on stdio."""

    def __init__(self, audit: AuditLog, limiter: RateLimiter, stdio_caller: Caller | None = None) -> None:
        self._audit = audit
        self._limiter = limiter
        self._stdio_caller = stdio_caller

    def _caller(self, ctx: ServerRequestContext[Any, Any]) -> Caller | None:
        """Use the token of this request, never of an earlier request in the same session."""
        if ctx.request is None:
            return self._stdio_caller
        return ctx.request.scope.get(CALLER_KEY)

    def _decide(self, caller: Caller | None, method: str, name: str) -> Access:
        if method == "tools/call":
            reason = denial(caller, name)
        elif caller is None:
            reason = "Not permitted: the request has no role."
        elif caller.role not in READER_ROLES:
            reason = f"'{name}' is not permitted for role '{caller.role}'."
        else:
            reason = None
        if reason or caller is None:
            return Access(caller, "denied", reason, "Use another tool, or ask the server owner for a different role.")
        if caller is not self._stdio_caller and (wait := self._limiter.wait_time(caller.key)):
            return Access(caller, "rate_limited", f"Rate limit reached: {self._limiter.per_minute} calls per minute.",
                          f"Wait {wait} seconds, then try again.")
        return Access(caller, "ok", None)

    async def __call__(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
        params = ctx.params or {}
        if ctx.method == "tools/call":
            name = str(params.get("name", ""))
            label, arguments = name, params.get("arguments") or {}
        elif ctx.method == "resources/read":
            name = str(params.get("uri", ""))
            label, arguments = f"resource:{name}", {}
        elif ctx.method == "prompts/get":
            name = str(params.get("name", ""))
            label, arguments = f"prompt:{name}", params.get("arguments") or {}
        else:
            return await call_next(ctx)

        access = self._decide(self._caller(ctx), ctx.method, name)
        role = access.caller.role if access.caller else "none"
        outcome: dict[str, Any] = {"status": "cancelled"}
        start = time.perf_counter()
        token = _access.set(access)
        try:
            if access.reason and ctx.method != "tools/call":
                raise MCPError(code=INVALID_REQUEST, message=f"{access.reason} {access.hint}")
            result = await call_next(ctx)
            outcome = self._describe(label, access, result)
            return result
        except Exception as exc:
            outcome = {"status": access.status if access.reason else "error", "error": str(exc)}
            raise
        finally:
            _access.reset(token)
            self._audit.write(role=role, tool=label, arguments=arguments,
                              duration_ms=(time.perf_counter() - start) * 1000, **outcome)

    @staticmethod
    def _describe(label: str, access: Access, result: HandlerResult) -> dict[str, Any]:
        """Status, row count and size of a reply, for the audit line."""
        if access.reason:
            return {"status": access.status, "error": access.reason}
        body = result if isinstance(result, Mapping) else {}
        data = body.get("structuredContent") or {}
        content = body.get("content") or []
        error = data.get("error")
        if body.get("isError") and content:
            error = content[0].get("text", "error")
        payload = data or body
        return {
            "status": "error" if error else "ok",
            "error": error,
            "rows": count_rows(label, data),
            "reply_chars": len(json.dumps(payload, ensure_ascii=False, default=str)),
        }

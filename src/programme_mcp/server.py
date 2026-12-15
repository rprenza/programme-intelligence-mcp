"""The MCP server: tools, resources and prompts over the programme data.

Local clients (stdio):   python -m programme_mcp.server
Remote clients (HTTP):   python -m programme_mcp.server --http --port 8765
"""
from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

import uvicorn
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from mcp.server.transport_security import TransportSecuritySettings
from schedule_copilot.db import SCHEMA_DOC
from starlette.requests import Request
from starlette.responses import JSONResponse

from programme_mcp import __version__, prompts
from programme_mcp.audit import AuditLog, redact_server_logs
from programme_mcp.auth import BearerAuth, Caller, ConfigError, RateLimiter
from programme_mcp.config import PROJECT_DIR, Settings
from programme_mcp.gate import Gate
from programme_mcp.tools import documents, programme, query
from programme_mcp.tools.common import Services

INSTRUCTIONS = """Read-only tools for construction programme revisions and project documents.
The tools compute every date, count, float and slip. Do not calculate these yourself.
Cite activities as [A0061] and documents as [file.md#1]. Call verify_citations before you give a final answer.
The server cannot change data or send anything. Ask a person to approve any email or message."""


def create_server(settings: Settings | None = None, http: bool = False) -> MCPServer:
    """Build the server. On stdio the role comes from the settings. Over HTTP it comes only from the token."""
    settings = settings or Settings.from_env()
    services = Services.open(settings)
    gate = Gate(
        audit=AuditLog(settings.audit_path, secrets=settings.tokens, echo=http),
        limiter=RateLimiter(settings.calls_per_minute),
        stdio_caller=None if http else Caller(settings.stdio_role),
    )
    mcp = MCPServer("programme-intelligence", title="Programme Intelligence", version=__version__,
                    instructions=INSTRUCTIONS, log_level=settings.log_level, middleware=[gate])
    programme.register(mcp, services)
    query.register(mcp, services)
    documents.register(mcp, services)
    prompts.register(mcp)
    _register_resources(mcp, services)
    return mcp


def _register_resources(mcp: MCPServer, services: Services) -> None:
    names = sorted({c.chunk_id.split("#")[0] for c in services.retriever.chunks})

    @mcp.resource("schema://programme", title="Programme database schema", mime_type="text/plain")
    def schema() -> str:
        """Tables, columns and rules of the programme database."""
        return SCHEMA_DOC

    @mcp.resource("docs://{name}", title="Project document", mime_type="text/markdown",
                  description=f"One project document. Names: {', '.join(names)}.")
    def document(name: str) -> str:
        if name not in names:  # only known names, so a path can never leave the docs folder
            raise ResourceError(f"Unknown document '{name}'. Valid names: {', '.join(names)}.")
        return (services.docs_dir / name).read_text(encoding="utf-8")


def create_http_app(settings: Settings) -> BearerAuth:
    """The HTTP app: the bearer token check first, then MCP at /mcp. /health is public and shows no data."""
    if not settings.tokens:
        raise ConfigError("HTTP mode needs a token. Set MCP_TOKEN or MCP_ROLE_TOKENS.")
    redact_server_logs(settings.tokens)
    mcp = create_server(settings, http=True)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    local = ["127.0.0.1:*", "localhost:*"]
    security = TransportSecuritySettings(
        allowed_hosts=[*local, *settings.allowed_hosts],
        allowed_origins=[f"http://{h}" for h in local] + [f"https://{h}" for h in settings.allowed_hosts],
    )
    # Stateless: each request stands alone, so any server instance can answer it.
    app = mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=security)
    return BearerAuth(app, settings.tokens)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="programme_mcp.server", description="Programme Intelligence MCP server")
    parser.add_argument("--http", action="store_true", help="serve over HTTP (default: stdio)")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this computer only)")
    parser.add_argument("--port", type=int, default=None, help="HTTP port (default: PORT, or 8765)")
    args = parser.parse_args(argv)
    load_dotenv(PROJECT_DIR / ".env")
    try:
        settings = Settings.from_env()
        if not args.http:
            create_server(settings).run("stdio")
            return
        port = args.port or int(os.environ.get("PORT") or 8765)
        # No access log: it would record full URLs, and someone may paste a token into one. The audit log has the calls.
        uvicorn.run(create_http_app(settings), host=args.host, port=port, log_level=settings.log_level.lower(),
                    access_log=False)
    except (ConfigError, FileNotFoundError) as exc:
        sys.exit(f"Cannot start: {exc}")


if __name__ == "__main__":
    main()

"""The MCP server: tools, resources and prompts over the programme data.

Run it on stdio:  python -m programme_mcp.server
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from schedule_copilot.db import SCHEMA_DOC

from programme_mcp import __version__, prompts
from programme_mcp.config import Settings
from programme_mcp.tools import documents, programme, query
from programme_mcp.tools.common import Services

INSTRUCTIONS = """Read-only tools for construction programme revisions and project documents.
The tools compute every date, count, float and slip. Do not calculate these yourself.
Cite activities as [A0061] and documents as [file.md#1]. Call verify_citations before you give a final answer.
The server cannot change data or send anything. Ask a person to approve any email or message."""


def create_server(settings: Settings | None = None) -> MCPServer:
    """Build the server. Tests pass their own settings."""
    services = Services.open(settings or Settings.from_env())
    mcp = MCPServer("programme-intelligence", title="Programme Intelligence", version=__version__,
                    instructions=INSTRUCTIONS)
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


def main() -> None:
    create_server().run("stdio")


if __name__ == "__main__":
    main()

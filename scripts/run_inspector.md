# MCP Inspector

MCP Inspector shows the tools, resources and prompts, and lets you call them by hand. It needs Node.js. Run these commands from the project folder.

## Local server (stdio)

```powershell
npx @modelcontextprotocol/inspector .venv/Scripts/python.exe -m programme_mcp.server
```

It opens a page in your browser. Connect, then open the Tools tab and list the tools. You should see 10 tools, 1 resource, 1 resource template and 2 prompts.

The default role is planner, so `query_programme` is refused. To use it, start Inspector as admin:

```powershell
npx @modelcontextprotocol/inspector -e MCP_STDIO_ROLE=admin .venv/Scripts/python.exe -m programme_mcp.server
```

## HTTP server

Start the server in one window. Set `MCP_TOKEN` in `.env` first.

```powershell
.venv\Scripts\python -m programme_mcp.server --http --port 8765
```

Start Inspector in a second window.

```powershell
npx @modelcontextprotocol/inspector
```

In the page, choose streamable HTTP, enter `http://localhost:8765/mcp`, and add the header `Authorization` with the value `Bearer <your token>`.

## Without a browser

This prints the tool list. It is useful for a quick check.

```powershell
npx @modelcontextprotocol/inspector --cli .venv/Scripts/python.exe -m programme_mcp.server --method tools/list
```

# Quick test with a tunnel

A tunnel gives the server on your computer a public HTTPS address. Perplexity Computer can then reach it. Use it for tests only, and stop it when you finish.

The address is public. The bearer token is what protects the server, so use a long random one.

## Cloudflare

**1. Install cloudflared** (once). Open a new window afterwards.

```powershell
winget install --id Cloudflare.cloudflared
```

**2. Start the tunnel first.** It shows an address like `https://some-random-words.trycloudflare.com`. No account is needed.

```powershell
cloudflared tunnel --url http://localhost:8765
```

**3. Add the host name to `.env`,** without `https://`. Set the token too.

```
MCP_TOKEN=<your token>
MCP_ALLOWED_HOSTS=some-random-words.trycloudflare.com
```

**4. Start the server in a second window.**

```powershell
.venv\Scripts\python -m programme_mcp.server --http --port 8765
```

**5. Test it.** The answer should be `{"status":"ok"}`.

```powershell
curl.exe https://some-random-words.trycloudflare.com/health
```

**6. Connect the client** to `https://some-random-words.trycloudflare.com/mcp` with the token.

The address changes each time you start the tunnel. Update `.env`, restart the server and update the client. Quick tunnels do not support server-sent events. This server does not need them, because it answers with plain JSON. See [Cloudflare's guide](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) for the current limits.

## ngrok

ngrok needs an account. Replace step 2 with this, and use the host name it shows.

```powershell
ngrok http 8765
```

## If it does not work

| Answer | Cause | Fix |
|---|---|---|
| `401` | Missing or wrong token | Check the header: `Authorization: Bearer <token>` |
| `421 Invalid Host header` | The host name is not allowed | Add it to `MCP_ALLOWED_HOSTS` and restart the server |
| `502` or `530` | The server or the tunnel is not running | Start both, on the same port |
| "Rate limit reached" | More than 60 calls in a minute | Wait, or raise `MCP_CALLS_PER_MINUTE` |

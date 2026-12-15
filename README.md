# Programme Intelligence MCP

An MCP server that lets an AI agent analyse construction programmes. It is built for Perplexity Computer and works with any MCP client.

**The agent reasons. The engine computes.** The server has no LLM inside. Every date, count, float and slip comes from SQL or Python, with the ids needed to cite it.

## The problem

Every month a contractor issues a new programme revision. Planners compare it with the last one by hand. They look for slippage, explain the causes and raise early warnings under the contract. This takes hours, and a wrong number costs money.

This server gives an agent the tools to do the comparison and prove each figure. A person still approves anything that is sent.

## How it works

```mermaid
flowchart LR
    PM[Project manager] -->|asks| C[Perplexity Computer<br/>or Claude Desktop]
    C -->|MCP over HTTPS + token<br/>or local stdio| G[Gate<br/>role, rate limit, audit]
    G --> T[10 read-only tools]
    T --> A[Analysis engine<br/>Python and SQL, no LLM]
    A --> D[(Programme database<br/>R01, R02)]
    T --> S[Project documents]
    G --> L[Audit log]
    C -->|draft report or email| H{Person approves}
    H -->|yes| E[Gmail, Drive, Slack]
```

The data is synthetic. It comes from [schedule-copilot](https://github.com/rprenza/schedule-copilot), which this project reuses without changes.

## Quick start

You need Python 3.11 or newer, and Git. The commands are for PowerShell. Put both repos in the same folder.

```powershell
git clone https://github.com/rprenza/schedule-copilot.git
git clone https://github.com/rprenza/programme-intelligence-mcp.git perplexity
cd perplexity
python -m venv .venv
.venv\Scripts\python -m pip install -e ../schedule-copilot -e ".[dev]"
.venv\Scripts\python -m pytest -q
```

On macOS or Linux, use `.venv/bin/python` instead of `.venv\Scripts\python`.

Then look at the tools in MCP Inspector (needs Node.js):

```powershell
npx @modelcontextprotocol/inspector .venv/Scripts/python.exe -m programme_mcp.server
```

More options: [scripts/run_inspector.md](scripts/run_inspector.md).

## Tools

| Tool | What it does | viewer | planner | admin |
|---|---|---|---|---|
| `list_revisions` | Revisions and data dates | yes | yes | yes |
| `compare_revisions` | Slips, criticality changes, float erosion, summary | summary only | yes | yes |
| `lookahead` | Open work in the next N weeks | yes | yes | yes |
| `get_critical_path` | Critical activities, grouped into linked segments | no | yes | yes |
| `explain_activity` | Details, drivers, slip and related documents | no | yes | yes |
| `check_data_quality` | Missing dates, duplicates, loops, open ends, broken links | no | yes | yes |
| `search_documents` | Search the project documents | no | yes | yes |
| `verify_citations` | Check every `[A0061]` and `[file.md#1]` in a draft | no | yes | yes |
| `get_schema` | Tables and columns | no | yes | yes |
| `query_programme` | One guarded, read-only SQL query | no | no | yes |

Resources: `schema://programme` and `docs://{name}`. Prompts: `monthly_update_report` and `early_warning_draft`. Viewers cannot use resources or prompts.

## Settings

Copy `.env.example` to `.env` and fill it in. The file explains each setting. Git ignores `.env`.

Make a token with this command. Use a different token for each role.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Run it over HTTP

Set `MCP_TOKEN` in `.env` first. The server does not start without a token.

```powershell
.venv\Scripts\python -m programme_mcp.server --http --port 8765
```

- MCP address: `http://localhost:8765/mcp`
- Health check: `http://localhost:8765/health` (public, shows no data)

To reach it from the internet for a quick test, see [scripts/tunnel.md](scripts/tunnel.md).

## Run it in Docker

`schedule-copilot` is outside this folder, so the build gets it by name.

```powershell
docker build --build-context copilot=../schedule-copilot -t programme-mcp .
```

```powershell
docker run --rm -p 8765:8080 --env-file .env programme-mcp
```

Keep `PROGRAMME_DB`, `PROGRAMME_DOCS` and `AUDIT_LOG` out of that `.env`, or they replace the paths inside the image.

## Deploy to Google Cloud Run

These steps create cloud resources and can cost money. Check the [pricing](https://cloud.google.com/run/pricing) first. `gcloud run deploy --source .` does not work here, because the build needs the sibling folder. Build on your computer and push the image.

**1. Set the names.** Change the project id.

```powershell
$PROJECT = "your-project-id"
$REGION = "europe-west2"
$NUMBER = gcloud projects describe $PROJECT --format "value(projectNumber)"
$HOSTNAME = "programme-mcp-$NUMBER.$REGION.run.app"
$IMAGE = "$REGION-docker.pkg.dev/$PROJECT/mcp/programme-mcp:v1"
```

**2. Turn on the services and create an image repository.**

```powershell
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com --project $PROJECT
gcloud artifacts repositories create mcp --repository-format=docker --location=$REGION --project $PROJECT
gcloud auth configure-docker "$REGION-docker.pkg.dev"
```

**3. Build and push the image.**

```powershell
docker build --platform linux/amd64 --provenance=false --build-context copilot=../schedule-copilot -t $IMAGE .
docker push $IMAGE
```

**4. Store the tokens in Secret Manager.** Save the two values in your password manager. You need them for the clients.

```powershell
$PLANNER = python -c "import secrets; print(secrets.token_urlsafe(32))"
$ADMIN = python -c "import secrets; print(secrets.token_urlsafe(32))"
"planner=$PLANNER,admin=$ADMIN" | gcloud secrets create programme-mcp-tokens --data-file=- --project $PROJECT
```

**5. Create an identity that can read only this secret.**

```powershell
gcloud iam service-accounts create programme-mcp --project $PROJECT
gcloud secrets add-iam-policy-binding programme-mcp-tokens --project $PROJECT --role roles/secretmanager.secretAccessor --member "serviceAccount:programme-mcp@$PROJECT.iam.gserviceaccount.com"
```

**6. Deploy.**

```powershell
gcloud run deploy programme-mcp --project $PROJECT --region $REGION --image $IMAGE --service-account "programme-mcp@$PROJECT.iam.gserviceaccount.com" --set-secrets "MCP_ROLE_TOKENS=programme-mcp-tokens:latest" --set-env-vars "MCP_ALLOWED_HOSTS=$HOSTNAME" --max-instances 1 --memory 512Mi --allow-unauthenticated
```

- `--allow-unauthenticated` lets requests reach the server. The server then checks the bearer token itself. Without this flag, Google asks for its own login and Perplexity cannot connect.
- `--max-instances 1` limits the cost and keeps the rate limit correct. The limit is counted in memory, for each instance.

**7. Test it.**

```powershell
curl.exe "https://$HOSTNAME/health"
```

The MCP address is `https://<HOSTNAME>/mcp`. If Cloud Run shows a different host name, add it to `MCP_ALLOWED_HOSTS`. Otherwise the server answers `421 Invalid Host header`.

**To remove everything:**

```powershell
gcloud run services delete programme-mcp --region $REGION --project $PROJECT
gcloud secrets delete programme-mcp-tokens --project $PROJECT
gcloud artifacts repositories delete mcp --location $REGION --project $PROJECT
gcloud iam service-accounts delete "programme-mcp@$PROJECT.iam.gserviceaccount.com" --project $PROJECT
```

## Connect Perplexity Computer

Perplexity runs in the cloud, so it needs the public HTTPS address from a tunnel or Cloud Run.

1. Open the connector settings and add a custom remote MCP connector.
2. Enter the address. It ends in `/mcp`.
3. Choose streamable HTTP, if it asks for a transport.
4. Choose API key authentication and enter the planner token. Do not give it the admin token.
5. Ask: "List the programme revisions and their data dates."

Names and menus change. Check the current steps in [Perplexity's help center](https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors). Your plan or your administrator may limit custom connectors.

**Check this first:** the server accepts only the header `Authorization: Bearer <token>`. Confirm that the connector sends the API key this way. This has not been tested yet.

## Connect Claude Desktop

Claude Desktop starts the server on your computer over stdio. It needs no token and no public address. Using a second client shows that the server is portable.

Add this to `claude_desktop_config.json` (Settings, then Developer, then Edit Config). Use your own full path. Then restart Claude Desktop.

```json
{
  "mcpServers": {
    "programme-intelligence": {
      "command": "C:\\path\\to\\perplexity\\.venv\\Scripts\\python.exe",
      "args": ["-m", "programme_mcp.server"],
      "env": { "MCP_STDIO_ROLE": "planner" }
    }
  }
}
```

## Security

- **Read-only.** The database is opened read-only. No tool writes, sends or calls the network.
- **Tokens.** Each token maps to one role. The server compares them in constant time and removes them from all logs.
- **One gate.** The role is checked on every request, for tools, resources and prompts.
- **SQL.** One `SELECT` over four tables. At most 50 rows and 2 seconds. SQLite enforces the table list itself.
- **Host check.** The server answers only for host names that you allow.
- **Rate limit.** 60 calls per minute for each token.

## Audit log

Every call adds one line to `logs/audit.jsonl`: time, role, tool, arguments, rows, reply size, duration and result. On Cloud Run the same lines go to Cloud Logging. Print a summary with:

```powershell
.venv\Scripts\python scripts/summarise_audit.py
```

## Known limits

- **The sample programme has weak logic.** In R02, 244 of 290 links do not match the planned dates, and the critical activities form 68 separate segments. The tools report this. They do not present a false critical path.
- **Slips are in calendar days.** The data has no working calendar.
- **`verify_citations` proves that an id exists.** It does not prove that the sentence is true. It returns the stored facts so that the client or a person can compare them.
- **Document search matches words, not meaning.**
- **Requests with a bad token are refused but not logged.**

## Project layout

```
src/programme_mcp/   server.py, gate.py, auth.py, audit.py, analysis.py, prompts.py, config.py, tools/
tests/               engine, server and security tests
scripts/             audit summary, Inspector and tunnel guides
case_study/          discovery, workflow map, test prompts, runs log, feedback, case study
PLAN.md              design decisions and risks
```

## Tests

```powershell
.venv\Scripts\python -m pytest -q --cov=programme_mcp
.venv\Scripts\ruff check .
```

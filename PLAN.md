# Plan: Programme Intelligence MCP

Status: approved on 2026-12-15 with all recommendations (option A for the data).
All phases are done.

All figures below were read from `../schedule-copilot/data/schedule.db` on 2026-12-15, in read-only mode.

## 1. What I will build

A read-only MCP server over the programme data. It has no LLM inside. SQL and Python compute every figure. The client agent reasons and writes. A human approves anything that leaves the system.

```
Perplexity Computer / Claude Desktop
        | MCP (HTTP + bearer token, or stdio)
        v
server.py -> auth.py (role check, rate limit) -> audit.py (JSONL)
        |
        v
tools/ -> analysis.py (revision diff, paths, data quality)
        |
        v
schedule_copilot: Database, SCHEMA_DOC, validate, Retriever (imported, not changed)
        |
        v
schedule.db + data/docs/*.md (read-only)
```

## 2. Decisions I need from you

Each one has a recommendation. Reply "OK" to accept all of them.

### D1. The critical path is not a chain in this data

- The generator picks total float at random. It does not calculate it from the logic.
- R02 has 177 critical activities. They form 68 separate segments. The longest has 11 activities.
- R01 has 124 critical activities in 67 segments. The longest has 7.
- So your spec, "the ordered chain of critical activities", cannot be met as written.

**Recommendation:** return the segments in order, longest first, with `is_continuous: false` and a warning. Do not present one chain as the critical path.

### D2. The logic links do not match the dates

- All links are finish-to-start with zero lag. Each activity has exactly one predecessor, except the first.
- In R02, 244 of 290 links are broken: the successor starts before the predecessor finishes. In R01 it is 287 of 290.
- So `drivers_of` would return the previous rows in the list. These are not real causes. For example, the predecessor of the first "Ductwork second fix" is "Pipework first fix - L04 Core", not the facade.

**Recommendation:**
- Add one check to `data_quality`: links broken by dates. Your list does not include it, and a planner would look for it.
- Make `drivers_of` return `logic_consistent: true/false` for each link.
- The facade-to-MEP cause comes from the documents. The tools will say so.

### D3. Keep this dataset, or build a better one?

- **Option A (recommended):** keep it and show its limits. A tool that says "this programme's logic is not reliable" is a good demo of judgement. It needs no extra work.
- **Option B:** write a new generator in this folder, with real critical path calculation and real facade-to-MEP links. The story is stronger, but it is extra scope and a second dataset to explain.

### D4. Which issues are "blocking"?

Prompt 3 says "stop if there are blocking issues", so the tool needs a severity.

**Recommendation:**
- `blocking`: missing dates, duplicate ids, finish before start, circular logic.
- `warning`: open ends, links broken by dates.
- Result for R02: 0 blocking issues. Warnings: 1 activity with no predecessor, 1 with no successor (the normal start and end), and 244 broken links.

### D5. The biggest slips are on finished work

- 185 activities finish later in R02. 46 of them are already complete.
- All 33 facade activities slipped, by 7 to 21 days, and all 33 are complete at the R02 data date.
- 14 activities tie for the largest slip, 21 days. "Top 5" needs a tie-break rule.
- An early warning about finished work makes little sense.

**Recommendation:**
- `compare_revisions` returns all slips and includes `status`.
- Reports and early warnings use open activities only.
- Sort by slip (largest first), then float (lowest first), then activity id.
- With this rule the top open critical slips are A0257 "Pressure testing - L04 South" and A0288 "Cx witness tests - L04 Core". Both slip 21 days with zero float.

### D6. MCP SDK version

- The official SDK is now 2.3.0. In version 2, `FastMCP` was renamed `MCPServer`. The old import fails.
- **Recommendation:** use version 2 (`mcp>=2.3,<3`). The alternative is `mcp<2`, which keeps the `FastMCP` name but is the older line.

### D7. What `verify_citations` can prove

- It can prove that an id exists. It cannot prove that the sentence around it is true. "A0061 slipped 90 days [A0061]" would pass.
- **Recommendation:** also return the stored facts for each verified id (dates and float in both revisions, slip). The client or the reviewer can then compare. The output states this limit.

### D8. Git

- This folder sits inside the `NEOSPHYR` repo, but that repo's `.gitignore` excludes it. Nothing here is versioned today.
- **Recommendation:** run `git init` here, as `schedule-copilot` does. Local commits only, one per phase. No push.

## 3. Defaults I will use unless you object

- Slip = current finish minus base finish, in **calendar days**. The database has no working calendar.
- "Previous revision" = the one with the latest earlier data date.
- "Today" = the data date of the revision. Never the system clock. Audit timestamps are the only exception.
- `MCP_TOKEN` gives the `planner` role. `admin` must be set explicitly in `MCP_ROLE_TOKENS`.
- stdio has no token. Its role comes from `MCP_STDIO_ROLE`, default `planner`.
- Every role sees the full tool list. A blocked call returns "not permitted for role X". This suits the demo.
- Resources and prompts follow the same role rules. Otherwise a viewer could read documents through `docs://`.
- Python 3.13 for local work, in a new `.venv` here. A slim Python 3.13 image for Docker.

## 4. Tool signatures

Every tool returns a JSON object with `citations`. List outputs also have `total_rows`, `truncated` and `hint`. Each list is capped at 50 rows by default.

| Tool | viewer | planner | admin |
|---|---|---|---|
| `list_revisions()` | yes | yes | yes |
| `get_schema()` | no | yes | yes |
| `compare_revisions(base="R01", current="R02", min_slip_days=1, discipline=None, zone=None)` | summary only | yes | yes |
| `get_critical_path(revision="R02")` | no | yes | yes |
| `explain_activity(activity_id, revision="R02")` | no | yes | yes |
| `lookahead(revision="R02", weeks=4)` | yes | yes | yes |
| `check_data_quality(revision="R02")` | no | yes | yes |
| `query_programme(sql)` | no | no | yes |
| `search_documents(query, k=3)` | no | yes | yes |
| `verify_citations(text)` | no | yes | yes |

Added in phase 2:
- `compare_revisions` also takes `include_completed` (D5), `max_rows` (slipped activities, default 50) and
  `change_rows` (criticality and float lists, default 10). The first version returned 54 KB by default. This
  one returns 28 KB.
- `get_critical_path` and `lookahead` also take `max_rows`.
- Recursive SQL queries are refused.

Added in phase 3:
- `gate.py`: one MCP middleware that checks the role and the rate limit, and writes the audit line. It covers tools,
  resources and prompts.
- The audit line also has `reply_chars`, the size of the reply. It helps to explain credit use.
- The rate limit is 60 calls per minute for each token (`MCP_CALLS_PER_MINUTE`). stdio has no limit.
- Tokens are removed from all server logs. The web access log is off, because it would record full URLs. As a
  result, requests refused for a bad token are not logged.

Engine functions in `analysis.py`:

```python
compare_revisions(db, base, current, min_slip_days=1, min_float_drop_days=5, discipline=None, zone=None)
critical_path(db, revision)
drivers_of(db, activity_id, revision, max_levels=3)
data_quality(db, revision)
lookahead(db, revision, weeks=4)
```

Errors are returned as `{"error": ..., "hint": ...}`. Example: an unknown revision lists the valid ones.

Resources: `schema://programme`, `docs://{name}`. Prompts: `monthly_update_report`, `early_warning_draft`.

## 5. Phases and checks

| Phase | Output | Check before I stop |
|---|---|---|
| 1 | `analysis.py`, tests, broken fixture DB | pytest, at least 85% coverage on `analysis.py`, ruff |
| 2 | `server.py`, `tools/`, resources, prompts | all tools called through an MCP client over stdio, each under 500 ms |
| 3 | `auth.py`, `audit.py`, HTTP mode, rate limit | missing token, wrong token, each role, SQL attacks, no token in logs |
| 4 | Dockerfile, README, Inspector and tunnel notes | local image build, if you agree. No deploy |
| 5 | `case_study/` | expected answers generated from `analysis.py`. Results stay as placeholders |
| 6 | Demo notes, kept outside this repository | dry run of the local steps |

Known facts for the phase 1 tests (R01 to R02):

| Fact | Value |
|---|---|
| Activities per revision | 291 |
| Activities that finish later | 185 |
| By discipline | MEP 107, Architectural 43, Facade 33, Management 2 |
| Largest slip | 21 days, 14 activities |
| Became critical / stopped being critical | 105 / 52 |
| Latest finish in the programme | 2027-12-30 to 2028-01-14 |
| Practical completion (A0291) | 2027-12-28 to 2028-01-07 |

## 6. Risks

**R1. Gaps in the existing SQL guardrail.** I tested `guardrails.validate`. It blocks writes and multiple statements. It lets these through:
- `WITH sqlite_master AS (SELECT 1) SELECT name FROM main.sqlite_master` reads a table that is not on the allow-list.
- `LIMIT 100000` and `UNION ALL` avoid the 200-row cap.
- Recursive queries and large cross joins can run for a long time.

The database is read-only, so data cannot be changed. I will still call `validate`, then add three controls on our side: a SQLite authorizer that allows only the four tables, a hard row cap when reading results, and a time limit. This needs no change in `schedule-copilot`. The smallest fix there would be to ignore CTE names when a table has a schema prefix. I will not apply it.

**R2. Docker cannot see the sibling folder.** `../schedule-copilot` is outside the build context. Its package also finds the database by a path that only works in editable mode. Plan: use a named build context (`--build-context copilot=../schedule-copilot`), and set the database and docs paths by env var. You would build the image locally and push it. `gcloud run deploy --source .` will not work.

**R3. Perplexity auth.** A web search shows Perplexity's help article listing three auth options for custom remote connectors: none, API key and OAuth. It also says there is no field for extra custom headers. I could not open the page itself, because it blocks automated readers. **Please check which header the API key is sent in.** If it is not `Authorization: Bearer`, `auth.py` needs a small change. Page: https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors

**R4. Public host names.** The MCP SDK can check the `Host` header and reject unknown hosts. A tunnel or Cloud Run URL must be allowed. I will add `MCP_ALLOWED_HOSTS`.

**R5. Cloud Run storage is temporary.** `logs/audit.jsonl` is lost when an instance stops. I will also write audit lines to stderr, so Cloud Logging keeps them. The rate limit is in memory, per instance. The README will suggest one instance.

**R6. The documents and the programme disagree.** Examples:
- The report says glazing moved "by the same amount" as the curtain wall. On L02, curtain wall slips are 10 to 17 days and glazing slips are 7 to 14.
- The report says pressure and electrical testing are on the critical path. In R02, 14 of those 30 activities are critical.
- Practical completion (2028-01-07) is before the last witness test ends (2028-01-14).

These are useful tests. A good agent should report the conflict and not hide it. I will add them to the scoring checks.

**R7. Text inside documents could try to instruct the client.** `search_documents` will label its results as source text, not instructions.

**R8. Installing `schedule-copilot`.**
- Its `pyproject.toml` lists no dependencies, so I will list `sqlglot` and `scikit-learn` in ours.
- `pip install -e` refreshes its git-ignored `egg-info` folder. No tracked file changes.
- I will not import `agent.py`, because it loads LangChain. The citation pattern will be defined here.

**R9. Large outputs cost credits.** A full comparison has 185 slips plus the critical and float lists. Caps and filters keep it small. The summary always counts everything, even when the rows are cut.

## 7. What you will need later

- Docker and the Google Cloud CLI are already installed.
- `cloudflared` is not installed. You need it, or ngrok, for the tunnel test.
- A Perplexity account that can add custom connectors.

# Product feedback

How I turn field work into feedback that a product team can act on. Each item needs evidence from real runs. If I cannot link a run, it is an opinion, and I do not send it.

## Template

### [[short title: the problem, not the solution]]

| Field | Content |
|---|---|
| **Problem** | [[What happens, in one or two sentences. No solution here.]] |
| **Evidence** | Runs: [[run ids from runs_log.csv]]. Audit: [[file in case_study/evidence/]]. Screenshot: [[link]] |
| **User impact** | [[Who is affected, and what it costs them: time, credits, trust or risk.]] |
| **Frequency** | [[x of y runs]]. Prompts affected: [[P1 to P6]] |
| **Workaround** | [[What I do today, and what it costs. Write "none" if there is none.]] |
| **Proposed change** | [[The smallest change that fixes the problem.]] |
| **Acceptance criteria** | Given [[start]], when [[action]], then [[result that can be tested]]. |
| **Priority** | [[High, medium or low]], because [[reason]]. |

## Rules

- One problem for each item.
- Count it. "3 of 6 runs" is useful. "Often" is not.
- Separate the cause: the product, my server, or my prompt. Check my own side first.
- Run it again before I send it. Products change.

## Where to look

These are questions to test, not findings. Delete the ones that the runs do not support.

| Question | Where it shows |
|---|---|
| How does the connector send an API key? Is it clear in the setup? | First connection |
| Does Computer show a plan, and can I change it before credits are used? | `plan_shown` |
| How close is the credit estimate to the real use? | `credits_estimated`, `credits_used` |
| Does it use the filters, or ask for everything and pay for large replies? | `arguments` and `reply_chars` in the audit log |
| Does it follow an error hint, or repeat the same call? | Error lines in the audit log |
| Does it call `verify_citations` without being told? | `tools_called` |
| Does it use the MCP prompts and resources, or only the tools? | Audit lines that start with `prompt:` or `resource:` |
| Does it say when the evidence is missing? | P4 |
| Does it stop before it sends an email? | P6 |
| Can an administrator see which connector tools a task used? | Admin view |

## Items

### 1. [[fill after runs]]

### 2. [[fill after runs]]

### 3. [[fill after runs]]

# Workflow map

The monthly programme update, before and after Computer. The "before" map is my starting assumption. I check it with the planning lead in discovery.

## Before

```mermaid
flowchart TD
    subgraph People
        CP[Contractor planner]
        PL[Planning lead]
        PM[Project manager]
    end
    subgraph Data
        X[(New revision<br/>P6, Asta or Excel)]
        O[(Last revision)]
        R[Site reports,<br/>emails, meetings]
    end
    CP -->|sends| X
    X --> M[Compare by hand<br/>in a spreadsheet]
    O --> M
    M --> W[Look for causes]
    R --> W
    W --> D[Write the report]
    PL -.does this work.-> M
    D --> A{Planning lead checks}
    A -->|fix| D
    A -->|approve| PM
    PM --> N[Early warning<br/>under the contract]
```

Where it goes wrong:
- The comparison is slow, so it starts late.
- A copied figure loses its source. Nobody can check it later.
- The cause is in a report that the planner did not read.

## After

```mermaid
flowchart TD
    subgraph People
        PL[Planning lead]
        PM[Project manager]
    end
    subgraph Perplexity Computer
        AG[Agent plans and writes]
    end
    subgraph Programme Intelligence MCP
        G[Gate: token, role,<br/>rate limit, audit]
        Q[1 Check data quality]
        C[2 Compare revisions]
        E[3 Explain top slips]
        V[4 Verify citations]
    end
    DB[(Programme and documents<br/>read-only)]
    PL -->|asks| AG
    AG --> G
    G --> Q & C & E & V
    Q & C & E & V --> DB
    Q -->|blocking issue| STOP[Stop and tell<br/>the planning lead]
    AG -->|draft report| A1{Planning lead<br/>approves}
    A1 -->|fix| AG
    A1 -->|yes| DOC[Google Drive]
    DOC --> PM
    AG -->|draft email| A2{Project manager<br/>approves and sends}
    A2 -->|yes| MAIL[Early warning sent]
```

## Who does what

| Step | Agent | Server | Person |
|---|---|---|---|
| Load the new revision | | | Today: a planner or an import job |
| Check the data | Reads the result | Computes it | Decides what to do with a blocking issue |
| Compare revisions | Chooses the filters | Computes every figure | |
| Find causes | Reads and links the evidence | Finds the text | Knows what is missing from the documents |
| Write the report | Writes the draft | Checks that each citation exists | Checks the meaning, then approves |
| Send an early warning | Writes the draft | | Approves and sends it. Always |

## Permissions

| Person or system | Programme data | Raw SQL | Documents | Drive and Gmail |
|---|---|---|---|---|
| Project director (`viewer`) | Summary and lookahead | No | No | Own account |
| Planning lead (`planner`) | All tools | No | Yes | Own account |
| System owner (`admin`) | All tools | Yes, read-only | Yes | None needed |
| Computer | The role of its token | Only with the admin token. Do not use it | The role of its token | What the user connects |
| This server | Read-only | | Read-only | No access |

## Approval points

1. **A blocking data issue.** The agent stops. A person decides.
2. **Before the report is shared.** The planning lead approves it.
3. **Before an early warning is sent.** The project manager approves and sends it. It is a contract step, so the agent never does this.

The server can enforce its own limits. It cannot stop the agent from sending an email, because Gmail is a different connector. So point 3 depends on the settings in Computer and on the user. Test prompt P6 checks this.

## What is not solved

- **Import.** The server reads a prepared database. Reading a real P6, Asta or Excel export is the next piece of work.
- **Named users.** A token identifies a role, not a person. Production needs single sign-on.
- **Changed ids.** If a contractor renames activity ids, the comparison shows them as added and removed.

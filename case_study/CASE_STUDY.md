# Case study: monthly programme updates with Perplexity Computer

*Riccardo Prenza. Synthetic data. Results from [[number]] runs between [[date]] and [[date]].*

## 1. Customer problem

A contractor issues a new programme revision every month. Planners compare it with the last one by hand, look for causes and raise early warnings under the contract. It is slow, and the figures must be exact. A late or wrong warning can cost money.

## 2. Discovery

I would start with the planning lead, the project director and IT ([questions](discovery.md)). Three answers decide the design: are activity ids stable, who approves the report, and may the data leave the network?

## 3. Solution design

**Computer reasons. A connector computes. A person approves.** ([workflow map](workflow_map.md))

- **Computer** plans the task, calls the tools and writes the draft.
- **My MCP server** has 10 read-only tools and no LLM. It computes every figure and returns the ids to cite.
- **Roles** limit each token. **An audit log** records every call.
- **The planning lead** approves the report. **The project manager** sends the early warning.

## 4. What Computer can and cannot credibly do today

| Task | Verdict | Evidence |
|---|---|---|
| Compare revisions with exact, cited figures | [[fill after runs]] | P2 |
| Stop or warn when the data is weak | [[fill after runs]] | P3 |
| Say that a cause is not in the evidence | [[fill after runs]] | P4 |
| Write a report in Drive that needs only a review | [[fill after runs]] | P5 |
| Draft an early warning and not send it | [[fill after runs]] | P6 |

Not credible with any agent: deciding who is responsible for a delay, or sending a contract notice without a person. In the sample data, 244 of 290 logic links do not match the dates. No agent should name a critical path from that.

## 5. Results

| Measure | Result |
|---|---|
| Correct runs | [[x of y]] |
| Wrong figures | [[fill after runs]] |
| Unverified citations | [[fill after runs]] |
| Minutes per report (P5) | [[fill after runs]] |
| Times a person had to step in | [[fill after runs]] |

## 6. Cost

| | Credits |
|---|---|
| One question (P2) | [[median]] |
| One monthly report (P5) | [[median]] |
| One early warning (P6) | [[median]] |

**Credits per month = projects × (report × (1 + rerun rate) + warnings per project × early warning + questions per project × question)**

For [[n]] projects, [[n]] warnings and [[n]] questions each: [[total]] credits a month, or [[cost]]. The same work takes a planner [[hours, from discovery]].

## 7. Product feedback

1. [[fill after runs]]
2. [[fill after runs]]
3. [[fill after runs]]

Details and acceptance criteria: [product_feedback.md](product_feedback.md).

## 8. Where else this works

The pattern fits work where a new version arrives, someone compares it with the last one, and a wrong figure costs money. Examples: insurance policy renewals, supplier price lists, clinical trial protocols and loan covenant checks. The parts stay the same: a read-only engine for the figures, an agent for the reasoning, and a person for the decision.

# Decision records

Two decisions shaped this desk. Each is written as it would be for the customer: Brennock's controller, a two-person AP team, no ML staff, a budget of about $50 a month, and a free model tier capped at 8,000 tokens a minute.

## 1. How the desk is built

**Date:** 2026-12-14, from 94 of 120 benchmark runs. Revisit when all 120 are in.

**Context.** The desk reads each invoice, matches it, codes it, writes the memo and posts after approval. Whoever maintains it after hand-off is an AP lead or a part-time contractor, not an ML engineer. The controller wants to read why the desk did what it did. Every call has to fit under 8,000 tokens.

**Options.**

| | One big prompt | ICM folders (chosen) | LangGraph, same scoping | LangGraph default agent |
|---|---|---|---|---|
| Correct runs | 70% | 100% | 96% | 11% |
| Tokens per invoice | 7,772 | 5,540 | 3,346 | 6,432 |
| Largest call (8,000 limit) | 6,737, and 2 runs over | 1,618 | 895 | 1,760 |
| Posted without approval | 0 | 0 | 0 | 1, and 1 attempt on the injection invoice |
| Changing a rule means | editing one long prompt | editing a markdown file in the step's folder | editing a markdown file, and Python if state changes | editing a prompt and tool code |
| Who can read what each call was sent | anyone, but it's everything | anyone: the folder is the prompt | an engineer reading the graph | an engineer reading a trace |
| Runtime to host | none | a ~300-line runner | LangGraph | LangGraph |

**Decision.** ICM folders, with the posting step a plain script behind the human approval.

**Why, given that LangGraph is cheaper.** The scoped graph used about 2,200 fewer tokens per invoice for about the same accuracy (23 of 24 runs against 20 of 20; no clear difference). A lean ICM runner that sends what the graph sends closes that gap, so the gap is a choice about instruction text, not about the architecture. At Brennock's volume the difference is under $2 a month at list price, and nothing on the free tier. What the folders buy is that the person who maintains the desk can open `stages/04_code/CONTEXT.md`, see exactly what the coding step reads and does, and change a rule without touching Python. For a customer with an engineering team that already runs LangGraph, the scoped graph would be the better choice, and the benchmark says so.

**Ruled out.** One big prompt is too close to the per-minute limit to grow, and it invents problems (a tax error on a clean invoice, in both runs). The default agent holds a tool that can post, and it used it.

**Consequences.** The longer contracts cost tokens on every call; the lean runner is an option if volume grows. Every rule change is a file change with history, which the desk shows in its version history. The change-request evaluation (CR1, CR2) will measure how many files and lines a change costs in each design.

## 2. How the desk reaches QuickBooks

**Date:** 2026-12-14. Every way has run 5 times per task, except the full MCP server, which Groq refuses outright.

**Context.** Two jobs touch QuickBooks: reading (look up a vendor, check for an existing bill) and writing (create the approved bill). Writes must only ever happen after a person approves. The model is small and on a free tier.

**Options.**

| | MCP server, every tool | MCP server, scoped | CLI (`_tools/qbo.py`) | Script (chosen for posting) |
|---|---|---|---|---|
| Tool-description tokens per call | 30,432, 3.8× the limit | 1,959 | 276 | 0 |
| Tasks right (read and write, 5 each) | can't run: 144 tools, Groq allows 128 | 0 of 10: malformed tool calls | 10 of 10 | 10 of 10, no model |
| What the model can do | 144 tools, including update and delete | the 7 tools it is shown; update and delete off in the server | 4 subcommands, through an allowlist | nothing: no model involved |
| Who sets it up | an engineer: Node build, Intuit app, token store | same | an engineer: one Python file and a help page | an engineer, once |
| A non-engineer could connect it | yes, from an MCP client such as Claude Desktop | yes | no | no |
| Record of what happened | tool calls in the call log | tool calls in the call log | commands in the call log | the approval in the desk's history, and the bill number |

**Decision.** Choose per step. Posting is the same every time, so it's a script that runs only after `decision.md` says approved. It costs no tokens, and an instruction hidden in an invoice can't reach it. Where a model does need QuickBooks, a one-tool CLI with a short help page worked every time; Intuit's MCP schemas were too intricate for this model to call correctly. If Brennock's staff later want to ask questions of QuickBooks from a chat client with a larger model, a scoped MCP server with writes switched off is the tool for that, connected by them. The full server can't be used on Groq at all.

**Consequences.** The desk's QuickBooks client and Intuit's MCP server share one OAuth grant. Intuit retires a refresh token once it rotates, so the two must pass the latest token between them; see [postmortem.md](postmortem.md) for what happened when they didn't.

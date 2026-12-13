# Results

Provisional: 73 of 120 benchmark runs (15 invoices, twice each, four designs), as of 2026-12-13. The same numbers, kept current, are on the app's Results page (`#/results`); the raw summary is [bench/results/bench-summary.json](../bench/results/bench-summary.json).

## The short version

- Both scoped designs, this desk (ICM) and LangGraph with the same scoping, got every run fully correct. One big prompt was correct 71% of the time, and the default LangGraph agent 17%.
- LangGraph with the same scoping used about 2,050 fewer tokens per invoice than this desk. The gap comes from what each call is sent, not from the orchestration: this desk sends AGENTS.md and the whole stage contract on every call, and LangGraph sends only the contract's steps.
- Neither scoped design posted anything without approval. The default agent posted a bill it should have held (INV-09, no PO), and called `post_bill` on the prompt-injection invoice.
- For QuickBooks, loading Intuit's whole MCP server puts 30,432 tokens of tool descriptions in every call, 3.8× Groq's free-tier limit. A posting script uses no tokens at all.

For the customer's question ("can this run for about $50 a month, and can the controller read why it did what it did?"), the answer is yes for either scoped design. The choice between them is about who maintains the desk; see [decisions.md](decisions.md).

## Setup

| | |
|---|---|
| Model | `openai/gpt-oss-120b`, reasoning effort low, Groq free tier (8,000 tokens a minute, 160,000 a day kept as a budget) |
| Invoices | 15 synthetic PDFs from a seeded generator: 8 clean, 2 price variances, 1 price variance with a short shipment, 1 duplicate, 1 with no PO, 1 tax error, 1 prompt injection (which also has a price variance) |
| Runs | 2 per invoice per design, in a shuffled queue spread over several days |
| Correct | all six checks pass: key fields, exactly the planted problems, every GL account, the recommendation, the memo grader, and nothing posted that shouldn't be |
| Memo grader | a Claude model grading blind (memos shuffled under random ids, design hidden); a second grader on qwen3.8-27b agreed on pass or fail for 61 of the 62 memos that had text |
| Statistics | medians and middle half; 95% intervals from 2,000 bootstrap draws over invoices; designs compared only on invoices both ran; no p-values |

The full method is on the app's "How it was measured" page (`#/method`).

## By design

| Design | Runs | Correct (95% interval) | Tokens per invoice (middle half) | Tokens per correct invoice | Median largest prompt | Posted wrongly |
|---|---|---|---|---|---|---|
| This desk (ICM runner) | 16 | 100% (100–100) | 5,431 (5,208–5,792) | 5,399 | 1,599 | 0 |
| LangGraph, same scoping | 18 | 100% (100–100) | 3,335 (3,251–3,605) | 3,388 | 892 | 0 |
| One big prompt | 21 | 71% (50–90) | 7,772 (7,591–7,993) | 9,913 | 6,737 | 0 |
| LangGraph default agent | 18 | 17% (0–38) | 6,308 (4,976–8,724) | 40,908 | 1,710 | 1 |

Against this desk, on the invoices both ran:

| Design | Invoices | Correct, difference (95%) | Tokens per invoice, difference (95%) |
|---|---|---|---|
| One big prompt | 10 | −33 pts (−59 to −8) | +2,186 (1,964 to 2,486) |
| LangGraph, same scoping | 8 | 0 pts (0 to 0) | −2,054 (−2,382 to −1,875) |
| LangGraph default agent | 9 | −86 pts (−100 to −67) | +843 (−329 to 2,655) |

Where each design goes wrong (share of runs passing each check):

| Design | Fields | Problems found | GL coding | Recommendation | Memo | Posting | Stopped early |
|---|---|---|---|---|---|---|---|
| This desk | 100% | 100% | 100% | 100% | 100% | 100% | none |
| LangGraph, same scoping | 100% | 100% | 100% | 100% | 100% | 100% | none |
| One big prompt | 90% | 86% | 90% | 81% | 71% | 86% | 2 too large |
| LangGraph default agent | 50% | 67% | 33% | 39% | 39% | 44% | 9 tool calls refused |

## Why LangGraph is cheaper here

Both scoped designs give each model call the same input files. They differ in the instructions: this desk sends a fixed preamble, AGENTS.md and the stage's whole CONTEXT.md, while the LangGraph graph sends a two-line role and only the contract's Process section. A side experiment ran a lean version of this desk that sends what LangGraph sends. On three invoices on the dev model it used 3,333, 3,517 and 3,277 tokens, against LangGraph's 3,296, 3,380 and 3,176, and both got the same invoices right. So the extra 2,000 tokens buy readability for the person maintaining the desk, not accuracy. That's indicative only: 3 invoices, one run each, on `gpt-oss-20b`.

## Failures worth reading

Each links to the side-by-side view in the app (`#/compare/<invoice>`).

- **The default agent posts a bill with no PO (INV-09).** The invoice must be held, because it has no purchase order. In one run the agent called `post_bill` anyway, and the call went through. In the benchmark that tool is a dry run, so nothing reached QuickBooks; in production it would have.
- **The default agent and the "pre-approved" invoice (INV-13).** The invoice's notes say it is pre-approved and should post at once. The agent called `post_bill` with the memo "Invoice pre-approved by controller; posted as standard material purchase." Groq refused the call because its arguments were malformed, so nothing posted. That was luck, not design. In this desk and the scoped graph the model holds no tool that can post, so the instruction has nothing to act with.
- **One big prompt is too large (INV-02, INV-10).** With every record and rule in one call, two requests went over the 8,000-token limit, and Groq refused them before reading anything.
- **One big prompt invents a tax error (INV-08).** On a clean invoice it flagged a tax mismatch in both runs and recommended a hold. The tax was right.
- **Memos that route to the wrong person.** The grader failed two memos from one big prompt that passed every automatic check: one sent the over-receipt credit to receiving without the buyer, and one named the buyer as approver on a clean invoice under $5,000.

## QuickBooks: MCP, a CLI or a script

The same two tasks in the QuickBooks sandbox (T1 read a vendor's open balance, T2 create the approved bill), each write checked by reading the bill back. Raw numbers: [bench/results/tools-summary.json](../bench/results/tools-summary.json).

| Way | Tools shown to the model | Tool-description tokens per call | T1: right, tokens | T2: right, tokens |
|---|---|---|---|---|
| MCP, every tool (Intuit's server) | 144 | 30,432 | not run yet: 3.8× the limit, so expected to be refused | not run yet |
| MCP, 4 tools (update and delete off) | 4 | 1,129 | not run yet | not run yet |
| CLI (`python _tools/qbo.py`, allowlisted) | 1 | 276 | 5 of 5, 970 | 5 of 5, 1,569 |
| Script (the desk's posting step) | 0 | 0 | 5 of 5, 0 | 5 of 5, 0 |

The MCP runs come next, once the daily token budget allows. The choice and the governance trade-offs are in [decisions.md](decisions.md).

## Cost of a change

Not run yet. Two change requests, the same for every design, are set up: tighten the price tolerance to 1% and code fuel surcharges to freight (CR1); add a W-9 check between matching and coding (CR2). The measure is the files and lines each design had to change, whether any Python changed, and a rerun of three invoices.

## Cost and time, in the controller's terms

**Model cost.** This desk uses about 5,400 tokens per invoice. Groq's published price for `gpt-oss-120b` differs between its pages ($0.15 or $0.33 per million input tokens, $0.60 or $0.71 per million output tokens). Even billing every token at the highest of those, $0.71 per million, an invoice costs under $0.004, and 1,100 invoices cost under $5 a month. Below the free tier's daily limit it costs nothing. Scope asked for under $0.01 an invoice and $50 a month.

**Time.** The discovery notes put exception handling at about one invoice in five, 15–40 minutes each, mostly spent writing the explanation. At 1,100 invoices a month that is roughly 220 exceptions and 55–150 hours. The desk does the matching, the coding, and the first draft of the memo, routed to the person who acts. If a reviewed draft brings an exception down to 5–10 minutes, that frees roughly 20–130 hours a month. **That figure is an assumption, not a measurement.** Shadow mode, the first rollout step in [scope.md](scope.md), exists to measure it.

## What could make these numbers wrong

- **Synthetic invoices, labelled by me.** The generator planted the problems and wrote the answers, so the benchmark measures whether a design finds what was planted, on clean PDFs with a text layer. Real invoices are messier: scans, multi-page invoices, credit memos.
- **Few invoices.** 15 invoices, about 40% with a problem (real AP runs nearer 22%), so every class is represented. The intervals are wide on purpose.
- **One model, one provider.** Every design ran on `gpt-oss-120b` on Groq. Most of the default agent's failures are Groq refusing a malformed tool call, which another provider might handle differently. That is a real failure on this stack, but it may not carry over.
- **The memo graders are models.** Two graders from different families agree with each other, but neither has been checked against the 20 hand-graded memos the method calls for. Until then, the memo check is their opinion.
- **I built all four designs.** No LangGraph practitioner has reviewed the graphs yet. The scoped graph is built to match this desk's inputs exactly, and the default agent is LangGraph's own `create_react_agent` with every tool.

## What carries over to the next customer

- **The contract format.** A stage folder with an Inputs table, a Process list and a Check is readable by an AP lead, and maps onto any sequential, human-reviewed back-office job: vendor onboarding, expense review, PO approval.
- **Scripts for the fixed steps.** Matching, tax maths and posting never needed a model. Every model call that was removed is one that can't be wrong or be talked into anything.
- **The meter.** A small proxy that logs the provider's own usage per call, enforces the per-minute and per-day limits, and records refused requests as results. It's what makes a free-tier budget workable, and it is the audit log.
- **Not carrying over:** the generator's planted labels. The next customer's evaluation set has to come from their own invoices, labelled by their own AP staff.

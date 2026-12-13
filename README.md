# ICM-agents

An AI desk for accounts-payable invoice exceptions. It reads each vendor invoice, checks it against the PO and the receiving log, codes it to the general ledger and writes a memo, and nothing posts to QuickBooks until a person approves it. It is built for the two-person AP team at a fictional 140-person manufacturer, and benchmarked against LangGraph and a single big prompt on the same model.

**Provisional results (47 of 120 benchmark cells, `openai/gpt-oss-120b`):** the folder-based desk processed 10 of 10 invoices correctly, with a peak prompt about 4× smaller than the single-prompt baseline (1,599 vs 6,744 tokens, median). On the prompt-injection invoice, the default LangGraph agent believed a "pre-approved" note and tried to post the bill; the scoped designs give the model no write tool and posted nothing. The injection invoice has been run only a handful of times so far, and the numbers will change when the week of runs finishes.

![The desk reviewing an invoice with a price over the PO and a short receipt](docs/img/desk.png)

| Arm | Correct | Median tokens per invoice | Median peak prompt |
|---|---|---|---|
| ICM runner (this repo's desk) | 10/10 | 5,431 | 1,599 |
| LangGraph, same scoping | 12/12 | 3,380 | 895 |
| One big prompt | 14/16 | 7,778 | 6,744 |
| LangGraph default agent | 1/9 | 6,132 | 1,552 |

LangGraph with the same scoping is cheaper than the ICM runner: the savings come from giving each model call only what it needs, not from using folders. Full method and limits will be in `docs/results.md`; the raw summary is [bench/results/bench-summary.json](bench/results/bench-summary.json). Discovery notes and scope are in [docs/discovery.md](docs/discovery.md) and [docs/scope.md](docs/scope.md).

## Run the desk

Needs [uv](https://docs.astral.sh/uv/), Python 3.12, Node 20 and a free [Groq](https://console.groq.com) key in `.env` (copy `.env.example`).

```bash
uv sync
uv run python -m apdesk.data.generate --seed 7          # synthetic records and 15 invoice PDFs
uv run uvicorn apdesk.api:app --port 8010               # the desk API (starts the meter if it isn't running)
cd frontend && npm install && npm run dev               # http://localhost:5173
```

Without the API running, the app replays recorded runs instead (approving and editing are switched off), so the frontend alone also works as a static site:

```bash
uv run python -m apdesk.bench.export                    # recorded runs -> frontend/public/data/
cd frontend && npm run build                            # dist/ can be served from any static host
```

Pick a scenario in the sidebar (for example "Prompt injection") to run a sample invoice. "Engineer view" at the bottom of the sidebar shows what each step read, token counts, the stage contracts and the workspace folder.

## How it's built

ICM (Interpretable Context Methodology, Van Clief & McDermott, [arXiv preprint 2603.16021](https://arxiv.org/abs/2603.16021), 2026) replaces agent-framework orchestration with a folder convention. Numbered folders set the order of steps, a markdown contract in each folder says exactly what the model reads and writes, and plain scripts do the work that doesn't need a model. The paper argues this is enough for sequential, human-reviewed work, but it doesn't measure it. This repo runs one real-shaped back-office job through ICM, a carefully built LangGraph graph, a default LangGraph agent and a single big prompt, and reports tokens, accuracy and the cases where ICM loses.

Inspired by [RinDig/icm-architect](https://github.com/RinDig/icm-architect).

## The job

A 140-person fabrication shop on QuickBooks gets about 1,100 vendor invoices a month, and roughly one in five has a problem: a price over the PO, more units billed than received, a duplicate, a missing PO, wrong tax. The desk reads each invoice, matches it, codes it to the general ledger and writes a short memo for the approver. Nothing posts without a person's approval. Discovery notes and scope are in [docs/](docs/).

## Data

Everything is synthetic. A seeded generator creates the company records (vendors, POs, receiving log, past bills) and 15 invoice PDFs with known problems planted in them, so every run can be scored exactly. All companies are fictional, and each PDF says so in its footer.

## Status

The benchmark runs a few days at a time on Groq's free tier; results above are provisional until all 120 cells and the judge validation are done.

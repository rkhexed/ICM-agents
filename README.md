# ICM-agents

An accounts-payable exception desk for a mid-sized manufacturer, built as an ICM workspace and measured against LangGraph on the same task.

ICM (Interpretable Context Methodology, Van Clief & McDermott, [arXiv preprint 2603.16021](https://arxiv.org/abs/2603.16021), 2026) replaces agent-framework orchestration with a folder convention. Numbered folders set the order of steps, a markdown contract in each folder says exactly what the model reads and writes, and plain scripts do the work that doesn't need a model. The paper argues this is enough for sequential, human-reviewed work, but it doesn't measure it. This repo runs one real-shaped back-office job through ICM, a carefully built LangGraph graph, a default LangGraph agent and a single big prompt, and reports tokens, accuracy and the cases where ICM loses.

Inspired by [RinDig/icm-architect](https://github.com/RinDig/icm-architect).

## The job

A 140-person fabrication shop on QuickBooks gets about 1,100 vendor invoices a month, and roughly one in five has a problem: a price over the PO, more units billed than received, a duplicate, a missing PO, wrong tax. The desk reads each invoice, matches it, codes it to the general ledger and writes a short memo for the approver. Nothing posts without a person's approval. Discovery notes and scope are in [docs/](docs/).

## Data

Everything is synthetic. A seeded generator creates the company records (vendors, POs, receiving log, past bills) and 15 invoice PDFs with known problems planted in them, so every run can be scored exactly. All companies are fictional, and each PDF says so in its footer.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync
uv run python -m apdesk.data.generate --seed 7   # writes data/ and desk/_shared/records/
```

## Status

Work in progress.

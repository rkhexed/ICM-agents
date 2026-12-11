# Brennock AP desk - the pipeline

The flow in one line: read the invoice, extract it, match it to the PO and receipt, code it, explain it, get approval, post it.

| Stage | Type | Job |
|---|---|---|
| `01_intake` | script | PDF to plain text |
| `02_extract` | model | text to invoice JSON |
| `03_match` | script | 3-way match, duplicates, tax |
| `04_code` | model | GL account per line |
| `05_memo` | model | exception memo and recommendation |
| `05b_approve` | person | approve or hold for posting |
| `06_post` | script | create the bill in QuickBooks |

Each stage's own `CONTEXT.md` holds its inputs, outputs and check.

Factory (stable, every run): `_shared/ap_policy.md`, `_shared/invoice_schema.md`, `_shared/chart_of_accounts.md`, `_shared/coding_rules.md`, `_shared/records/`
Product (new each run): `inbox/` and each stage's `output/`

Status is whatever exists: a stage is complete when its `output/` holds its artifact and its `check.md` says pass. A `.gitkeep` that only keeps the empty folder in git does not count.

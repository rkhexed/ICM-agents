---
type: script
---
# 03_match - match to PO, receipt and history

One job: compare the invoice with the PO, the receiving log and past bills, and list every exception with its numbers.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../02_extract/output/invoice.json` | all | what the vendor billed |
| Reference (every run) | `../../_shared/ap_policy.md` | frontmatter | tolerances and tax rate the script applies |
| Reference (every run) | `../../_shared/records/purchase_orders.json` | all | what was ordered, at what price |
| Reference (every run) | `../../_shared/records/receipts.json` | all | what receiving logged |
| Reference (every run) | `../../_shared/records/bill_history.json` | all | past bills, for duplicates and GL candidates |

## Process
1. Run `python _tools/match.py stages/02_extract/output/invoice.json stages/03_match/output`
2. It writes `exceptions.json` (empty list means a clean match) and `gl_candidates.json` (per line, the accounts this vendor's past lines were coded to).

## Outputs
- `exceptions.json` -> `output/`
- `gl_candidates.json` -> `output/`

## Check
`match.py` writes `check.md`: pass when it ran on a valid invoice. Exceptions are findings, not failures.

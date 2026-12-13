---
type: script
---
# 06_post - create the bill in QuickBooks

One job: turn the approved invoice and coding into a QuickBooks bill.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../05b_approve/output/decision.md` | all | posting needs approved as its first line |
| Working (this run) | `../02_extract/output/invoice.json` | all | the bill's header and lines |
| Working (this run) | `../04_code/output/coding.json` | all | the account per line |
| Working (this run) | `../03_match/output/exceptions.json` | all | the matched vendor id |

## Process
1. Run `python _tools/post_bill.py stages/06_post/output`
2. It stops unless `decision.md` says `approved`. It writes `bill.json`; with `QBO_POST=1` it also creates the bill in QuickBooks through `apdesk.qbo` (no model involved), otherwise it is a dry run.

## Outputs
- `bill.json` -> `output/`

## Check
`post_bill.py` writes `check.md`: fail if the bill total differs from the invoice total.

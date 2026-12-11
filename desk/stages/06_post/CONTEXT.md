---
type: script
---
# 06_post - create the bill in QuickBooks

One job: turn the approved invoice and coding into a QuickBooks bill.

## Inputs
- Working (this run): `../05b_approve/output/decision.md`
- Working (this run): `../02_extract/output/invoice.json`
- Working (this run): `../04_code/output/coding.json`
- Working (this run): `../03_match/output/exceptions.json`

## Process
1. Run `python _tools/post_bill.py stages/06_post/output`
2. It stops unless `decision.md` says `approved`. Without QuickBooks credentials it writes `bill.json` as a dry run instead of posting.

## Outputs
- `bill.json` -> `output/`

## Check
`post_bill.py` writes `check.md`: fail if the bill total differs from the invoice total.

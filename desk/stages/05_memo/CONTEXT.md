---
type: llm
output: output/memo.md
---
# 05_memo - explain exceptions, recommend

One job: write the memo the approver reads before deciding.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../02_extract/output/invoice.json` | all | vendor, number, PO and totals to name |
| Working (this run) | `../03_match/output/exceptions.json` | all | every exception and its numbers |
| Working (this run) | `../04_code/output/coding.json` | all | the accounts chosen |
| Reference (every run) | `../../_shared/ap_policy.md` | Who acts on each exception | who must act on each exception |
| Reference (every run) | `references/memo_style.md` | all | tone and length |

Do NOT load: POs, receipts, bill history, the chart of accounts.

## Process
1. First line exactly `Recommendation: APPROVE`, `Recommendation: HOLD` or `Recommendation: REJECT`. APPROVE only when exceptions.json lists none. REJECT only for DUPLICATE. Otherwise HOLD.
2. Then 3 to 5 sentences. Name every exception with its numbers from exceptions.json. Never state a number that isn't in the inputs.
3. Say who must act, per the routing table in ap_policy.md.

## Outputs
- `memo.md` -> `output/`

## Check
Run `python _tools/check_memo.py stages/05_memo/output/memo.md`: it writes `check.md`, fail if the first line isn't a recommendation or the recommendation contradicts exceptions.json.

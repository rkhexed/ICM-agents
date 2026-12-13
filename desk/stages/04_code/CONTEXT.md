---
type: llm
output: output/coding.json
---
# 04_code - pick a GL account per line

One job: choose one general-ledger account for every invoice line.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../02_extract/output/invoice.json` | all | the lines to code |
| Working (this run) | `../03_match/output/gl_candidates.json` | all | accounts this vendor's similar lines used before |
| Reference (every run) | `../../_shared/chart_of_accounts.md` | all | the only accounts allowed |
| Reference (every run) | `../../_shared/coding_rules.md` | all | rules that override the candidates |

Do NOT load: POs, receipts, exceptions, the AP policy.

## Process
1. Choose exactly one account per line from chart_of_accounts.md.
2. Follow coding_rules.md in order; a rule beats the candidates.
3. If no account clearly fits, choose the best one and set `"confidence": "low"`.
4. Output only JSON: `{"lines": [{"line_no": 1, "account": "5010", "confidence": "high", "reason": "12 words or fewer"}]}`

## Outputs
- `coding.json` -> `output/`

## Check
Run `python _tools/check_accounts.py stages/04_code/output/coding.json`: it writes `check.md`, fail if a line is uncoded or an account isn't in the chart.

---
type: gate
---
# 05b_approve - a person approves posting

One job: a person reads the memo and decides whether this bill posts.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../05_memo/output/memo.md` | all | the recommendation and its reasons |
| Working (this run) | `../04_code/output/coding.json` | all | the coding the approver may change |

## Process
1. The approver reads the memo and the coding.
2. They write `decision.md`, first line `approved` or `held: <why>`. They may edit `coding.json` first.

## Outputs
- `decision.md` -> `output/`

## Check
The person is the check. `06_post` refuses to run unless the first line of `decision.md` is `approved`.

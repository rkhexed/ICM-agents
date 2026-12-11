# Brennock AP desk

This workspace turns one vendor invoice PDF into a coded, checked bill ready to post to QuickBooks, plus a short memo that explains any exception. It is the accounts-payable desk for Brennock Fabrication LLC, a fictional 140-person manufacturer.

## Where things live

| Folder | What it holds |
|---|---|
| `inbox/` | this run's invoice PDF |
| `stages/` | the pipeline, in execution order |
| `_shared/` | factory: AP policy, schema, chart of accounts, coding rules, company records |
| `_tools/` | scripts the stages call |
| `setup/` | one-time factory configuration |

## Route by what just happened

| If | Go to | Then stop at |
|---|---|---|
| a new invoice landed in `inbox/` | [01_intake](stages/01_intake/CONTEXT.md) | the stage's check |
| a stage's `check.md` says pass | the next numbered stage | that stage's check |
| a `check.md` says fail | that stage's `output/`: a person fixes the file | rerun the check |
| asked for status | scan `stages/*/output/` and every `check.md` | report what exists |

## The one rule

Nothing moves to the next stage until the last one's check passes, and nothing posts to QuickBooks without a person's approval in `stages/05b_approve/output/decision.md`.

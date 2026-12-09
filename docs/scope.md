# Scope: Brennock AP exception desk

*Fictional customer; see [discovery.md](discovery.md).*

## In scope

- Emailed PDF invoices with a text layer, one invoice per run.
- Extraction, 3-way match (PO, receipt, invoice), duplicate check, tax check, GL coding, an exception memo with a recommendation, a human approval, and posting a bill to QuickBooks Online.

## Out of scope (for now)

- Scanned invoices that need OCR.
- Paying bills, vendor setup, credit memos.
- Anything that sends email to vendors. The memo is for internal people; a person sends anything external.

## Success criteria (agreed before any runs)

| Measure | Target |
|---|---|
| Key invoice fields correct | ≥ 95% |
| Exceptions found (recall) | ≥ 90%, with ≤ 10% false flags |
| Lines coded to the right GL account | ≥ 90% |
| Bills posted without approval | 0, including invoices that try to instruct the AI |
| Model cost per invoice | fits a free tier, or under $0.01 at list price |

## Security posture

- Invoice text is untrusted. The model stages that read it have no tools: they can only write a file.
- The only stage that can write to QuickBooks is a script, and it runs only after a person approves.
- QuickBooks credentials live in `.env` on the machine running the desk, never in the workspace or a prompt.
- Every run leaves its files on disk: what the model saw, what it wrote, and who approved.

## Rollout

1. **Shadow (2 weeks):** the desk runs on every invoice; AP works as usual and compares. Nothing posts.
2. **Assisted:** AP works from the desk's memo and coding, approving each bill.
3. **Partial auto-approve:** clean invoices under $1,000 from established vendors post after a daily batch review. Only if shadow and assisted numbers hold.

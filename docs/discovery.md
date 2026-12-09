# Discovery: Brennock Fabrication AP desk

*Brennock Fabrication is a fictional company. This document is written the way a real discovery call would be written up, and the numbers are typical of a company that size, not measured at a real one.*

**Who:** the controller (owner of AP), one AP specialist, the purchasing lead.
**Company:** 140 people, Akron OH, metal fabrication. QuickBooks Online Advanced. No AI contract, no data team. IT is one generalist plus an MSP.

## What they told us

**The repeating unit of work** is one vendor invoice. About 1,100 arrive a month, mostly as emailed PDFs from around 60 vendors.

**One run, start to finish:** the AP specialist opens the PDF, keys it into QuickBooks as a bill, finds the PO, checks the prices and quantities against the PO and the receiving log, picks the expense account, and either approves it or emails someone about a problem.

**Where they stop and check:**
- Before keying: "is this even ours, and have we seen it before?" (duplicates cost them twice last year).
- After matching: "does it match the PO and what we actually received?"
- Before posting: the controller signs off on anything with a problem or over $5,000.

**What's the same every run:** the price tolerance (2%), the tax rule (6.75% on goods, not freight or services), the chart of accounts, who handles each kind of problem, and coding habits ("freight is always 6410").

**What's new every run:** the invoice, and whatever the matching turns up.

**What "done" looks like:** a correct bill in QuickBooks, or a short note to the right person saying exactly what's wrong and what to do.

**Pain:** about one invoice in five has an exception. Each takes 15–40 minutes, mostly writing the email that explains the problem. The specialist says the matching is tedious but easy; explaining it is the slow part.

**Constraints they stated:**
- "Nothing posts without me seeing it." (controller)
- "If it makes a call, I need to see why, in words I can check." (controller)
- Budget: "maybe $50 a month, and I'd rather it was zero."
- No one on staff will maintain Python. They can edit a document.

## What that means for the design

| They said | Design choice |
|---|---|
| matching is tedious but rule-based | `03_match` is a script, not a model |
| explaining is the slow part | `05_memo` is a model stage, held to the numbers the script found |
| nothing posts without the controller | `05b_approve` is a person; `06_post` refuses without `approved` |
| "I need to see why" | every stage writes a plain file; the memo names every number |
| nobody maintains Python | tolerances, rules and routing live in markdown under `_shared/` |
| $0–50 a month | three small model calls per invoice; free-tier model; no framework runtime to host |

# Setup questionnaire - configure the desk for a new company

Answers go into `_shared/`. Every run reads them; no run re-asks them.

1. What tolerances does AP allow on price and quantity, and what's the sales tax rule? (becomes the frontmatter of `_shared/ap_policy.md`)
2. Who acts on each kind of exception? (becomes the routing table in `_shared/ap_policy.md`)
3. Paste the chart of accounts AP codes to, with a "use for" note per account. (becomes `_shared/chart_of_accounts.md`)
4. Which coding habits always hold, whatever history says? (becomes `_shared/coding_rules.md`)
5. How should a memo read? Paste one the approver liked. (becomes `stages/05_memo/references/memo_style.md`)
6. Where do POs, receipts and past bills come from? (export to `_shared/records/`; in production a script pulls them from QuickBooks)

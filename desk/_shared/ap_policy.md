---
price_tolerance_pct: 2        # invoice unit price may exceed the PO price by at most this much
sales_tax_rate_pct: 6.75      # Summit County, OH; goods only, never freight or services
freight_max_without_po: 150
controller_approval_over: 5000
---
# AP policy - tolerances and who acts on each exception

The numbers above are read by `_tools/match.py`. Change them here, not in code.

## Who acts on each exception

| Exception | Meaning | Who acts | What they do |
|---|---|---|---|
| PRICE_VARIANCE | unit price over the PO price by more than the tolerance | the PO's buyer | confirm the new price or ask the vendor for a credit memo |
| QTY_OVER_RECEIPT | invoice bills more units than receiving logged | receiving, then the buyer | recount; ask the vendor to credit the unreceived units |
| DUPLICATE | this vendor's invoice number was already billed | AP | reject; tell the vendor the date it was billed |
| NO_PO | no PO number, or the PO doesn't exist | the requester | raise a PO, or the controller approves non-PO spend |
| TAX_MISMATCH | sales tax differs from the rate on taxable lines | AP | ask the vendor for a corrected invoice |
| NOT_ON_PO | a line's SKU isn't on the PO | the PO's buyer | amend the PO or dispute the line |
| VENDOR_UNKNOWN | vendor not in the vendor list | AP lead | vendor setup and W-9 before anything else |

Any invoice over $5,000 also needs the controller's approval, exceptions or not.

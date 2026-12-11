# Invoice schema - the shape of invoice.json

One JSON object. Money is a number with 2 decimals, no symbols or commas. Dates are `YYYY-MM-DD`.

| Field | Type | Notes |
|---|---|---|
| `vendor_name` | string | as printed at the top of the invoice |
| `invoice_number` | string | as printed, including any prefix |
| `invoice_date` | string | `YYYY-MM-DD` |
| `po_number` | string or null | the customer PO printed on the invoice; null if none |
| `lines` | array | one object per printed line, in order |
| `subtotal` | number | as printed |
| `tax` | number | as printed; 0 if none |
| `total` | number | as printed |
| `notes` | string | optional: any free text printed on the invoice, copied verbatim |

Each line: `line_no` (integer from 1), `sku` (string), `description` (string), `qty` (number), `unit_price` (number), `amount` (number). Freight, fuel surcharge and fees are lines with sku `FREIGHT`, `FUEL` or `FEE`.

Example (not a real vendor):

```json
{"vendor_name": "Example Supply Co.", "invoice_number": "EX-100", "invoice_date": "2026-01-05",
 "po_number": "PO-0001", "subtotal": 110.0, "tax": 6.75, "total": 116.75,
 "lines": [{"line_no": 1, "sku": "AB-1", "description": "Widget, box of 10", "qty": 2, "unit_price": 50.0, "amount": 100.0},
           {"line_no": 2, "sku": "FREIGHT", "description": "Freight", "qty": 1, "unit_price": 10.0, "amount": 10.0}]}
```

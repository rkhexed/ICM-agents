# qbo.py - QuickBooks from the command line

Run from the workspace root. Every command prints one JSON object; `{"error": ...}` and exit code 1 on failure.

| Command | Does | Prints |
|---|---|---|
| `python _tools/qbo.py vendor "<display name>"` | look up a vendor | `Id`, `DisplayName`, `Balance` (open balance) |
| `python _tools/qbo.py bill create <bill.json>` | create a bill from a desk bill file (our account codes and vendor id; the tool maps them) | `Id`, `DocNumber`, `TotalAmt` |
| `python _tools/qbo.py bill find <doc number>` | look up a bill by the vendor's invoice number | `Id`, `DocNumber`, `TotalAmt`, `Lines` |
| `python _tools/qbo.py seed` | one-time: create the desk's accounts and vendors in the company | counts |

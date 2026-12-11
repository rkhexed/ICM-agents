"""06_post: python _tools/post_bill.py <out_dir>  (run from the workspace root)

Refuses unless stages/05b_approve/output/decision.md starts with `approved`.
Writes bill.json (dry run). Real QuickBooks posting arrives with _tools/qbo.py.
"""
import json
import sys
from pathlib import Path

from apdesk.core import build_bill, load_json, write_check

out = Path(sys.argv[1])
decision = Path("stages/05b_approve/output/decision.md")
first = decision.read_text().strip().splitlines()[0].strip().lower() if decision.exists() else ""
if first != "approved":
    sys.exit(write_check(out, [f"not approved ({first or 'no decision.md'})"]))
inv, e1 = load_json(Path("stages/02_extract/output/invoice.json"))
coding, e2 = load_json(Path("stages/04_code/output/coding.json"))
exc, e3 = load_json(Path("stages/03_match/output/exceptions.json"))
errors = [e for e in (e1, e2, e3) if e]
if errors:
    sys.exit(write_check(out, errors))
bill = build_bill(inv, coding, exc.get("vendor_id"))
(out / "bill.json").write_text(json.dumps(bill, indent=1) + "\n")
lines_total = round(sum(ln["Amount"] for ln in bill["Line"]), 2)
sys.exit(write_check(out, [] if abs(lines_total - inv["total"]) < 0.005
                     else [f"bill lines sum to {lines_total}, invoice total is {inv['total']}"]))

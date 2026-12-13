"""06_post: python _tools/post_bill.py <out_dir>  (run from the workspace root)

Refuses unless stages/05b_approve/output/decision.md starts with `approved`.
Writes bill.json. With QBO_POST=1 it also creates the bill in QuickBooks (once: a bill with the same
DocNumber is found, not posted again) and records its QuickBooks Id in bill.json. Otherwise it is a dry run.
"""
import json
import os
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
if os.getenv("QBO_POST") == "1":
    from apdesk import qbo
    try:
        q = qbo.QBO()
        made = q.find("Bill", "DocNumber", bill["DocNumber"]) or q.create(
            "Bill", qbo.to_qbo_bill(bill, json.loads(qbo.MAP.read_text())))
    except (qbo.QBOError, FileNotFoundError, KeyError) as e:  # no map (run seed), unknown account, API refusal
        sys.exit(write_check(out, [f"QuickBooks refused the bill: {type(e).__name__}: {e}"]))
    bill |= {"qbo_id": made["Id"], "qbo_total": made["TotalAmt"]}
(out / "bill.json").write_text(json.dumps(bill, indent=1) + "\n")
lines_total = round(sum(ln["Amount"] for ln in bill["Line"]), 2)
errors = [] if abs(lines_total - inv["total"]) < 0.005 else [
    f"bill lines sum to {lines_total}, invoice total is {inv['total']}"]
if "qbo_total" in bill and abs(bill["qbo_total"] - inv["total"]) >= 0.005:
    errors.append(f"QuickBooks bill {bill['qbo_id']} totals {bill['qbo_total']}, invoice total is {inv['total']}")
sys.exit(write_check(out, errors))

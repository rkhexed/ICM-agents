"""QuickBooks from the command line, for people and agents. Usage: desk/_tools/qbo.md. Run from the workspace root."""
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from apdesk import qbo
from apdesk.core import chart_names, load_records

load_dotenv(qbo.ROOT / ".env")
USAGE = "usage: qbo.py vendor <name> | bill create <bill.json> | bill find <doc number> | seed"


def main(argv: list[str]) -> dict:
    q = qbo.QBO()
    match argv:
        case ["vendor", name]:
            v = q.find("Vendor", "DisplayName", name)
            return {"Id": v["Id"], "DisplayName": v["DisplayName"], "Balance": v.get("Balance", 0)} if v else \
                {"error": f"no vendor named {name}"}
        case ["bill", "create", path]:
            b = q.create("Bill", qbo.to_qbo_bill(json.loads(Path(path).read_text()), json.loads(qbo.MAP.read_text())))
            return {"Id": b["Id"], "DocNumber": b.get("DocNumber"), "TotalAmt": b["TotalAmt"]}
        case ["bill", "find", doc]:
            b = q.find("Bill", "DocNumber", doc)
            return {"Id": b["Id"], "DocNumber": doc, "TotalAmt": b["TotalAmt"], "Lines": len(b["Line"])} if b else \
                {"error": f"no bill {doc}"}
        case ["seed"]:
            m = q.seed(chart_names(Path("_shared/chart_of_accounts.md")), load_records(Path("_shared"))["vendors"])
            return {"accounts": len(m["accounts"]), "vendors": len(m["vendors"])}
    return {"error": USAGE}


if __name__ == "__main__":
    try:
        out = main(sys.argv[1:])
    except qbo.QBOError as e:
        out = {"error": str(e)}
    print(json.dumps(out))
    sys.exit(1 if "error" in out else 0)

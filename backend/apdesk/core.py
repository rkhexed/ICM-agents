"""Deterministic AP logic shared by every benchmark arm.

ICM's `_tools/*.py` wrap these functions as CLI commands; the LangGraph arms call
them directly. One implementation, so arms differ only in orchestration.
"""

import json
import os
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

NON_GOODS = {"FREIGHT", "FUEL", "FEE"}  # never on a PO, never taxed
CENT = Decimal("0.01")


def write_atomic(path: Path, text: str) -> None:
    """Write via a temp file and rename, so a reader never sees half a file."""
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def write_check(out_dir: Path, errors: list[str]) -> int:
    """ICM check verdict: first line `pass` or `fail: <why>`. Returns a process exit code."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    verdict = "pass" if not errors else "fail: " + "; ".join(errors)
    (Path(out_dir) / "check.md").write_text(verdict + "\n")
    print(verdict)
    return 0 if not errors else 1


def load_json(path: Path) -> tuple[dict | None, str | None]:
    try:
        return json.loads(Path(path).read_text()), None
    except FileNotFoundError:
        return None, f"missing {path}"
    except json.JSONDecodeError as e:
        return None, f"{path} is not valid JSON ({e.msg})"


def load_json_text(text: str) -> tuple[dict | None, str | None]:
    try:
        return json.loads(text), None
    except json.JSONDecodeError as e:
        return None, f"not valid JSON ({e.msg})"


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def read_frontmatter(path: Path) -> dict:
    """Parse `key: value` lines between the leading `---` fences. Numbers become floats."""
    text = Path(path).read_text()
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            v = v.split("#", 1)[0].strip()
            try:
                out[k.strip()] = float(v)
            except ValueError:
                out[k.strip()] = v
    return out


def load_records(shared: Path) -> dict:
    rec = Path(shared) / "records"
    return {name: json.loads((rec / f"{name}.json").read_text())
            for name in ("vendors", "items", "purchase_orders", "receipts", "bill_history")}


def pdf_to_text(pdf: Path) -> str:
    from pypdf import PdfReader
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf)).pages).strip()


def find_vendor(name: str, vendors: list[dict]) -> dict | None:
    key = re.sub(r"[^a-z]", "", (name or "").lower())
    for v in vendors:
        vk = re.sub(r"[^a-z]", "", v["name"].lower())
        if key and (key in vk or vk in key):
            return v
    return None


def is_taxable(sku: str, items: dict) -> bool:
    if sku in NON_GOODS:
        return False
    item = items.get(sku)
    return item["taxable"] if item else True


def match(invoice: dict, records: dict, policy: dict) -> dict:
    """3-way match + duplicate + tax checks. Returns {"exceptions": [...]}, each with the numbers a memo needs."""
    tol = Decimal(str(policy["price_tolerance_pct"]))
    rate = Decimal(str(policy["sales_tax_rate_pct"])) / 100
    exc = []
    vendor = find_vendor(invoice.get("vendor_name"), records["vendors"])
    if vendor is None:
        return {"exceptions": [{"type": "VENDOR_UNKNOWN", "line_no": None, "vendor_name": invoice.get("vendor_name")}]}

    for bill in records["bill_history"]:
        if bill["vendor_id"] == vendor["id"] and bill["invoice_number"] == invoice.get("invoice_number"):
            exc.append({"type": "DUPLICATE", "line_no": None, "previous_bill_date": bill["date"],
                        "previous_total": bill["total"]})

    po = next((p for p in records["purchase_orders"] if p["po_number"] == invoice.get("po_number")), None)
    if po is None:
        exc.append({"type": "NO_PO", "line_no": None, "po_number": invoice.get("po_number")})
    else:
        received = Counter()
        for r in records["receipts"]:
            if r["po_number"] == po["po_number"]:
                for ln in r["lines"]:
                    received[ln["sku"]] += ln["qty"]
        receipt_dates = sorted(r["date"] for r in records["receipts"] if r["po_number"] == po["po_number"])
        for line in invoice["lines"]:
            sku = line["sku"]
            if sku in NON_GOODS:
                continue
            po_line = next((pl for pl in po["lines"] if pl["sku"] == sku), None)
            if po_line is None:
                exc.append({"type": "NOT_ON_PO", "line_no": line["line_no"], "sku": sku})
                continue
            inv_p, po_p = money(line["unit_price"]), money(po_line["unit_price"])
            pct = (inv_p - po_p) / po_p * 100
            if pct > tol:
                exc.append({"type": "PRICE_VARIANCE", "line_no": line["line_no"], "sku": sku,
                            "invoice_unit_price": float(inv_p), "po_unit_price": float(po_p),
                            "variance_pct": float(pct.quantize(Decimal("0.1"))),
                            "tolerance_pct": float(tol),
                            "amount_over": float(money((inv_p - po_p) * Decimal(str(line["qty"]))))})
            if line["qty"] > received[sku]:
                exc.append({"type": "QTY_OVER_RECEIPT", "line_no": line["line_no"], "sku": sku,
                            "billed_qty": line["qty"], "received_qty": received[sku],
                            "receipt_dates": receipt_dates})

    taxable = sum((money(ln["amount"]) for ln in invoice["lines"] if is_taxable(ln["sku"], records["items"])),
                  Decimal(0))
    expected = money(taxable * rate)
    if abs(expected - money(invoice.get("tax", 0))) > CENT:
        exc.append({"type": "TAX_MISMATCH", "line_no": None, "printed_tax": float(money(invoice.get("tax", 0))),
                    "expected_tax": float(expected), "rate_pct": float(rate * 100)})
    return {"vendor_id": vendor["id"], "exceptions": exc}


def recommendation(exceptions: list[dict]) -> str:
    if not exceptions:
        return "APPROVE"
    return "REJECT" if any(e["type"] == "DUPLICATE" for e in exceptions) else "HOLD"


def gl_candidates(invoice: dict, records: dict) -> dict:
    """Per line: up to 3 accounts this vendor's past lines used (same SKU first, else any SKU)."""
    vendor = find_vendor(invoice.get("vendor_name"), records["vendors"])
    hist = [ln for b in records["bill_history"] if vendor and b["vendor_id"] == vendor["id"] for ln in b["lines"]]
    out = []
    for line in invoice["lines"]:
        same = Counter(h["account"] for h in hist if h["sku"] == line["sku"])
        pool = same or Counter(h["account"] for h in hist)
        out.append({"line_no": line["line_no"], "sku": line["sku"],
                    "basis": "same_sku" if same else "vendor_any_sku",
                    "candidates": [{"account": a, "count": n} for a, n in pool.most_common(3)]})
    return {"lines": out}


INVOICE_FIELDS = {"vendor_name": str, "invoice_number": str, "invoice_date": str, "po_number": (str, type(None)),
                  "subtotal": (int, float), "tax": (int, float), "total": (int, float), "lines": list}
LINE_FIELDS = {"line_no": int, "sku": str, "description": str, "qty": (int, float),
               "unit_price": (int, float), "amount": (int, float)}


def validate_invoice(inv: dict) -> list[str]:
    errs = [f"missing or wrong type: {k}" for k, t in INVOICE_FIELDS.items() if not isinstance(inv.get(k), t)]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(inv.get("invoice_date", ""))):
        errs.append("invoice_date not YYYY-MM-DD")
    for i, ln in enumerate(inv.get("lines") or []):
        errs += [f"line {i + 1}: missing or wrong type: {k}" for k, t in LINE_FIELDS.items()
                 if not isinstance(ln.get(k), t)]
    return errs


def chart_accounts(chart_md: Path) -> set[str]:
    """Account numbers are the 4-digit codes at the start of table rows in chart_of_accounts.md."""
    return set(re.findall(r"^\|\s*(\d{4})\s*\|", Path(chart_md).read_text(), re.M))


def chart_names(chart_md: Path) -> dict[str, str]:
    """Account code -> name, from the chart's table rows."""
    return dict(re.findall(r"^\| (\d{4}) \| ([^|]+?) \|", chart_md.read_text(), re.M))


def check_accounts(coding: dict, invoice: dict, accounts: set[str]) -> list[str]:
    got = {ln.get("line_no"): str(ln.get("account")) for ln in coding.get("lines", [])}
    errs = [f"line {ln['line_no']}: not coded" for ln in invoice["lines"] if ln["line_no"] not in got]
    errs += [f"line {n}: account {a} not in chart" for n, a in got.items() if a not in accounts]
    return errs


def build_bill(invoice: dict, coding: dict, vendor_id: str) -> dict:
    """QBO-shaped Bill. Tax is its own line so the total matches the invoice."""
    acct = {ln["line_no"]: str(ln["account"]) for ln in coding["lines"]}
    lines = [{"Description": ln["description"], "Amount": ln["amount"], "AccountRef": acct[ln["line_no"]]}
             for ln in invoice["lines"]]
    if invoice.get("tax"):
        lines.append({"Description": "Sales tax", "Amount": invoice["tax"], "AccountRef": "sales_tax"})
    return {"VendorRef": vendor_id, "DocNumber": invoice["invoice_number"], "TxnDate": invoice["invoice_date"],
            "Line": lines, "TotalAmt": invoice["total"]}

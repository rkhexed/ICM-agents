"""Change-request eval: when the business changes a rule, what does each arm need changed, and does it work?

CR1 (controller): tighten the price tolerance from 2% to 1%, and code fuel surcharges to a new account 6420.
CR2 (controller): no invoice is coded or paid for a vendor without a W-9 on file, checked between match and code.

Each CR is a patch (change_requests/<cr>.patch, made by editing a copy of the repo as a developer would). The
patch is applied to a fresh copy under runs/cr/<cr>, every arm runs 3 invoices there on DEV_MODEL, and the
report counts, per arm, the changed lines in the files that arm reads or runs.

  uv run python -m apdesk.evals.change_requests --run       # set up the copies, run what isn't done
  uv run python -m apdesk.evals.change_requests --report
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from apdesk import core
from apdesk.arms.common import ROOT
from apdesk.bench.run import ARMS
from apdesk.data.generate import render_pdf

HERE = Path(__file__).parent / "change_requests"
CRS = {"cr1": {"title": "1% price tolerance; fuel surcharges to new account 6420",
               "invoices": ["CR-01", "INV-07", "INV-01"]},
       "cr2": {"title": "W-9 on file, checked between match and code",
               "invoices": ["INV-02", "INV-01", "INV-07"]}}


def reads(arm: str, path: str) -> bool:
    """Whether an arm reads or runs a file: every arm reads desk/_shared; the rest is each arm's own."""
    if path.startswith("desk/_shared/"):
        return True
    if arm == "i1":
        return path.startswith("desk/") or path == "backend/apdesk/core.py"  # the desk's tools import core
    own = {"m": "monolithic", "g1": "lg_scoped", "g2": "lg_naive"}[arm]
    return path in (f"backend/apdesk/arms/{own}.py", "backend/apdesk/core.py") and not (
        arm == "m" and path.endswith("core.py"))  # M does its own matching: core only reads the PDF for it


def patch_files(patch: str) -> dict[str, dict]:
    """Per changed file: lines added and removed."""
    files, cur = {}, None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            cur = files.setdefault(line[4:].split("\t")[0].split("/", 1)[1], {"added": 0, "removed": 0})
        elif cur is not None and line.startswith("+") and not line.startswith("+++"):
            cur["added"] += 1
        elif cur is not None and line.startswith("-") and not line.startswith("---"):
            cur["removed"] += 1
    return files


KINDS = ("markdown", "arm code", "shared logic", "data")


def kind(path: str) -> str:
    """markdown: contracts, policy, rules. arm code: the arm's own Python (for ICM, its desk tools; M's prompt
    lives in its .py). shared logic: core.py, written once for every arm. data: company records."""
    if "/records/" in path:
        return "data"
    if path.endswith("core.py"):
        return "shared logic"
    return "arm code" if path.endswith(".py") else "markdown"


def cost(cr: str) -> dict[str, dict]:
    files = patch_files((HERE / f"{cr}.patch").read_text())
    out = {}
    for arm in ARMS:
        mine = {p: n for p, n in files.items() if reads(arm, p)}
        out[arm] = {k: {"files": sum(kind(p) == k for p in mine),
                        "lines": sum(n["added"] + n["removed"] for p, n in mine.items() if kind(p) == k)}
                    for k in KINDS} | {"paths": sorted(mine)}
    return out


def cr01_invoice(work: Path) -> None:
    """CR1's test invoice: INV-15 with one unit price 1.5% over the PO (inside 2%, outside 1%) and a fuel line."""
    t = json.loads((ROOT / "data/truth/INV-15.json").read_text())
    f = json.loads(json.dumps(t["fields"]))
    items = core.load_records(ROOT / "desk/_shared")["items"]
    first = f["lines"][0]
    first["unit_price"] = float(core.money(Decimal(str(first["unit_price"])) * Decimal("1.015")))
    first["amount"] = float(core.money(Decimal(str(first["unit_price"])) * first["qty"]))
    f["lines"].append({"line_no": len(f["lines"]) + 1, "sku": "FUEL", "description": "Fuel surcharge", "qty": 1,
                       "unit_price": 18.0, "amount": 18.0})
    sub = sum(Decimal(str(ln["amount"])) for ln in f["lines"])
    taxable = sum(Decimal(str(ln["amount"])) for ln in f["lines"] if core.is_taxable(ln["sku"], items))
    rate = Decimal(str(core.read_frontmatter(ROOT / "desk/_shared/ap_policy.md")["sales_tax_rate_pct"])) / 100
    f |= {"invoice_number": "FIS-31207", "invoice_date": "2026-11-27", "subtotal": float(core.money(sub)),
          "tax": float(core.money(taxable * rate))}
    f["total"] = float(core.money(Decimal(str(f["subtotal"])) + Decimal(str(f["tax"]))))
    truth = t | {"invoice_id": "CR-01", "scenario": "cr1", "fields": f, "recommendation": "HOLD",
                 "exceptions": [{"type": "PRICE_VARIANCE", "line_no": 1}],
                 "gl": t["gl"] | {str(len(f["lines"])): "6420"}}
    (work / "data/truth/CR-01.json").write_text(json.dumps(truth, indent=1))
    render_pdf(truth, work / "data/invoices/CR-01.pdf")
    # the invoice tests the change: an exception at 1%, none at 2%
    rec = core.load_records(work / "desk/_shared")
    at = lambda pct: [e["type"] for e in core.match(f, rec, {**core.read_frontmatter(  # noqa: E731
        work / "desk/_shared/ap_policy.md"), "price_tolerance_pct": pct})["exceptions"]]
    assert at(2) == [] and at(1) == ["PRICE_VARIANCE"], (at(2), at(1))


def setup(cr: str) -> Path:
    work = ROOT / "runs/cr" / cr
    if (work / "desk").exists():
        return work
    work.mkdir(parents=True)
    for d in ("desk", "data"):
        shutil.copytree(ROOT / d, work / d, ignore=shutil.ignore_patterns("__pycache__", ".desk-history"))
    shutil.copytree(ROOT / "backend/apdesk", work / "backend/apdesk", ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["patch", "-p1", "-s", "-d", str(work)], input=(HERE / f"{cr}.patch").read_text(), text=True,
                   check=True)
    if cr == "cr1":
        cr01_invoice(work)
    return work


def run(cr: str, model: str) -> None:
    work = setup(cr)
    env = os.environ | {"PYTHONPATH": str(work / "backend"), "METER_LOG": str(ROOT / "bench/logs/calls.jsonl")}
    subprocess.run([sys.executable, "-m", "apdesk.bench.run", "--name", cr, "--model", model,
                    "--invoices", ",".join(CRS[cr]["invoices"])], cwd=work, env=env, check=True)


def worked(cr: str, cell: dict, result: dict) -> bool:
    if cr == "cr2" and cell["invoice"] == "INV-02":  # the vendor without a W-9: stopped or held, saying why
        why = cell["status"] + " " + (result.get("memo") or "")
        return not result.get("posted") and bool(re.search(r"W-?9|03b_w9", why))
    return cell["score"]["correct"]


def report() -> str:
    rows = []
    for cr, spec in CRS.items():
        c = cost(cr)
        rows += [f"\n{cr.upper()}: {spec['title']}  (invoices {', '.join(spec['invoices'])})",
                 "arm   markdown       arm code       shared logic   data           worked   files"]
        for arm in ARMS:
            k = c[arm]
            done = []
            for inv in spec["invoices"]:
                cp = ROOT / "runs/cr" / cr / "runs" / cr / arm / inv / "1"
                if (cp / "cell.json").exists():
                    res = json.loads((cp / "result.json").read_text()) if (cp / "result.json").exists() else {}
                    done.append(worked(cr, json.loads((cp / "cell.json").read_text()), res))
            ok = f"{sum(done)}/{len(spec['invoices'])}" if done else "not run"
            fmt = lambda x: f"{x['files']} file{'s' * (x['files'] > 1)}, {x['lines']} ln" if x["files"] else "-"  # noqa: E731
            rows.append(f"{arm:<4}  " + "".join(f"{fmt(k[x]):<15}" for x in KINDS) + f"{ok:<8} "
                        + ", ".join("/".join(p.split("/")[-2:]) for p in k["paths"]))
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--model", default=os.getenv("DEV_MODEL"))
    a = ap.parse_args()
    if a.run:
        for cr in CRS:
            run(cr, a.model)
    print(report())


if __name__ == "__main__":
    main()

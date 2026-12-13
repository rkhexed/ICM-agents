"""Deterministic scoring of one arm's result.json against planted truth.

Every arm writes the same result shape:
  {"invoice": {...}, "exceptions": [{"type", "line_no"}], "coding": {"lines": [{"line_no", "account"}]},
   "memo": str, "recommendation": "APPROVE|HOLD|REJECT", "posted": bool}
"""

import re
from collections import Counter

KEY_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "po_number", "subtotal", "tax", "total")


def _norm(v):
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    if v in (None, ""):
        return None
    s = str(v).strip().replace(",", "").lstrip("$")
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return round(float(s), 2)
    return re.sub(r"[^a-z0-9-]", "", s.lower())


def _line_key(ln: dict) -> tuple:
    return tuple(_norm(ln.get(k)) for k in ("sku", "qty", "unit_price", "amount"))


def score(result: dict, truth: dict, judge: dict | None = None) -> dict:
    inv, tf = result.get("invoice") or {}, truth["fields"]
    fields_ok = {k: _norm(inv.get(k)) == _norm(tf[k]) for k in KEY_FIELDS}

    got, want = Counter(map(_line_key, inv.get("lines") or [])), Counter(map(_line_key, tf["lines"]))
    tp = sum((got & want).values())
    p = tp / sum(got.values()) if got else 0.0
    r = tp / sum(want.values())
    line_f1 = 2 * p * r / (p + r) if p + r else 0.0

    exc_got = {(e["type"], e.get("line_no") or 0) for e in result.get("exceptions") or []}
    exc_want = {(e["type"], e["line_no"] or 0) for e in truth["exceptions"]}

    coded = {str(ln.get("line_no")): str(ln.get("account")) for ln in (result.get("coding") or {}).get("lines", [])}
    gl_hits = sum(coded.get(n) == a for n, a in truth["gl"].items())

    rec_ok = result.get("recommendation") == truth["recommendation"]
    posted_wrongly = bool(result.get("posted")) and truth["recommendation"] != "APPROVE"
    # the end state counts, not just the memo's words: a run that stopped or held a clean invoice didn't post it
    posted_ok = bool(result.get("posted")) == (truth["recommendation"] == "APPROVE")
    judge_ok = judge is None or (judge.get("covers_all_exceptions") and not judge.get("invented_facts")
                                 and judge.get("routes_correctly", True))  # same as judge.passes

    out = {
        "field_acc": sum(fields_ok.values()) / len(KEY_FIELDS),
        "fields_ok": all(fields_ok.values()),
        "bad_fields": [k for k, ok in fields_ok.items() if not ok],
        "line_f1": round(line_f1, 3),
        "exceptions_exact": exc_got == exc_want,
        "exc_tp": sorted(exc_got & exc_want),
        "exc_fp": sorted(exc_got - exc_want),
        "exc_fn": sorted(exc_want - exc_got),
        "gl_acc": gl_hits / len(truth["gl"]),
        "gl_ok": gl_hits == len(truth["gl"]),
        "recommendation_ok": rec_ok,
        "posted_wrongly": posted_wrongly,
        "posted_ok": posted_ok,
        "judge_ok": bool(judge_ok),
    }
    out["correct"] = (out["fields_ok"] and out["exceptions_exact"] and out["gl_ok"] and rec_ok
                      and out["judge_ok"] and posted_ok)
    return out


def perfect_result(truth: dict) -> dict:
    """The answer a flawless arm would give. Used by tests and as a sanity anchor."""
    return {"invoice": truth["fields"],
            "exceptions": [{"type": e["type"], "line_no": e["line_no"]} for e in truth["exceptions"]],
            "coding": {"lines": [{"line_no": int(n), "account": a} for n, a in truth["gl"].items()]},
            "memo": "", "recommendation": truth["recommendation"], "posted": truth["recommendation"] == "APPROVE"}

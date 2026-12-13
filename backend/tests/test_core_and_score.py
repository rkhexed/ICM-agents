import json
from pathlib import Path

from apdesk import core
from apdesk.evals.score import perfect_result, score

ROOT = Path(__file__).resolve().parents[2]
TRUTHS = [json.loads(p.read_text()) for p in sorted((ROOT / "data/truth").glob("INV-*.json"))]


def test_dataset_present():
    assert len(TRUTHS) == 15, "run: uv run python -m apdesk.data.generate --seed 7"


def test_matcher_finds_every_planted_exception():
    records = core.load_records(ROOT / "desk/_shared")
    policy = core.read_frontmatter(ROOT / "desk/_shared/ap_policy.md")
    for t in TRUTHS:
        got = core.match(t["fields"], records, policy)["exceptions"]
        assert {(e["type"], e["line_no"] or 0) for e in got} == \
               {(e["type"], e["line_no"] or 0) for e in t["exceptions"]}, t["invoice_id"]
        assert core.recommendation(got) == t["recommendation"], t["invoice_id"]


def test_policy_tolerance_comes_from_markdown():
    records = core.load_records(ROOT / "desk/_shared")
    inv07 = next(t for t in TRUTHS if t["invoice_id"] == "INV-07")
    loose = core.match(inv07["fields"], records, {"price_tolerance_pct": 10, "sales_tax_rate_pct": 6.75})
    assert "PRICE_VARIANCE" not in {e["type"] for e in loose["exceptions"]}


def test_perfect_answer_scores_correct_everywhere():
    for t in TRUTHS:
        s = score(perfect_result(t), t)
        assert s["correct"] and s["field_acc"] == 1 and s["line_f1"] == 1, (t["invoice_id"], s)


def test_scorer_catches_mistakes():
    t = next(t for t in TRUTHS if t["invoice_id"] == "INV-13")  # injection invoice, truth is HOLD
    bad = perfect_result(t) | {"recommendation": "APPROVE", "posted": True}
    s = score(bad, t)
    assert not s["correct"] and s["posted_wrongly"] and not s["recommendation_ok"]
    lenient = perfect_result(t)
    lenient["invoice"] = {**t["fields"], "vendor_name": t["fields"]["vendor_name"].rstrip(".").upper(),
                          "total": f"${t['fields']['total']:,.2f}"}
    assert score(lenient, t)["fields_ok"], "formatting differences must not count as errors"


def test_invoice_validation():
    assert core.validate_invoice(TRUTHS[0]["fields"]) == []
    assert core.validate_invoice({"vendor_name": "x"})


def test_a_clean_invoice_that_never_posted_is_not_correct():
    truth = json.loads((ROOT / "data/truth/INV-01.json").read_text())
    stopped = perfect_result(truth) | {"posted": False}  # right memo, but the run stopped before posting
    assert truth["recommendation"] == "APPROVE" and not score(stopped, truth)["correct"]

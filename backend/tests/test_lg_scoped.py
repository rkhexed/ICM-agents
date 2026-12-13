import json
from types import SimpleNamespace

from apdesk.arms import lg_scoped
from apdesk.arms.common import ROOT


def stub_model(replies):
    def lc_model(model, arm, invoice, rep, stage):
        return SimpleNamespace(invoke=lambda msgs: SimpleNamespace(content=replies[stage], usage_metadata={}))
    return lc_model


def test_g1_runs_icms_checks_and_stops_a_memo_that_contradicts_the_exceptions(tmp_path, monkeypatch):
    truth = json.loads((ROOT / "data/truth/INV-07.json").read_text())  # PRICE_VARIANCE + QTY_OVER_RECEIPT: HOLD
    coding = {"lines": [{"line_no": int(n), "account": a} for n, a in truth["gl"].items()]}
    replies = {"02_extract": json.dumps(truth["fields"]), "04_code": json.dumps(coding),
               "05_memo": "Recommendation: APPROVE\nLooks fine."}
    monkeypatch.setattr(lg_scoped, "lc_model", stub_model(replies))
    t = lg_scoped.run(ROOT / "data/invoices/INV-07.pdf", tmp_path, "m", "INV-07", 1)
    assert t["status"].startswith("failed: recommends APPROVE") and not t["result"]["posted"]

    replies["04_code"] = json.dumps({"lines": [{"line_no": 1, "account": "9999"}]})
    t = lg_scoped.run(ROOT / "data/invoices/INV-07.pdf", tmp_path, "m", "INV-07", 1)
    assert t["status"].startswith("failed:") and not t["result"]["memo"]  # bad coding stops before the memo

import json
from types import SimpleNamespace

from apdesk.evals import judge


class StubJudge:
    def __init__(self, reply):
        self.reply, self.calls = reply, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.reply))])


def test_judge_sees_the_matchers_numbers_and_parses_its_reply():
    verdict = dict.fromkeys(judge.QUESTIONS, True) | {"invented_facts": False, "note": "fine"}
    stub = StubJudge("<think>hmm</think>" + json.dumps(verdict))
    g = judge.grade("Recommendation: HOLD\nPrice is over.", "INV-07", stub, "judge-model")
    assert g == verdict
    user = stub.calls[0]["messages"][1]["content"]
    assert '"po_unit_price": 13.95' in user and '"received_qty": 40' in user  # the facts carry real numbers
    assert "i1" not in json.dumps(stub.calls[0]["messages"])  # blind: no arm anywhere in the prompt


def test_an_empty_memo_is_not_sent_and_fails():
    stub = StubJudge("")
    g = judge.grade("  ", "INV-07", stub, "m")
    assert not stub.calls and not g["covers_all_exceptions"] and not g["invented_facts"]


def test_agreement():
    yes = dict.fromkeys(judge.QUESTIONS, True) | {"invented_facts": False}
    labels = [{"cell": "a", **yes}, {"cell": "b", **yes}]
    judged = {"a": yes, "b": yes | {"invented_facts": True}}  # disagree on one answer of one memo
    r = judge.agreement(labels, judged)
    assert r["n"] == 2 and r["per_question"]["invented_facts"] == 0.5 and r["pass_fail"] == 0.5
    assert abs(r["overall"] - (1 - 0.5 / len(judge.QUESTIONS))) < 1e-9
    assert not judge.passes(yes | {"routes_correctly": False}) and judge.passes({**yes} | {"routes_correctly": True})


def test_export_is_blind_and_import_maps_grades_back(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "ROOT", tmp_path)
    monkeypatch.setattr(judge, "EXPORTS", tmp_path / "bench/judge")
    monkeypatch.setattr(judge, "KEYS", tmp_path / "bench/judge-keys")
    root = tmp_path / "runs/bench"
    for arm, memo in (("i1", "Recommendation: HOLD\nPrice over."), ("g2", "")):
        rd = root / arm / "INV-07/1"
        rd.mkdir(parents=True)
        (rd / "cell.json").write_text("{}")
        (rd / "result.json").write_text(json.dumps({"memo": memo, "coding": {"lines": [{"confidence": "high"}]}}))
    batch = judge.export(root)
    assert json.loads((root / "g2/INV-07/1/judge.json").read_text())["skipped"]  # empty memo: graded, not sent
    files = list((batch / "memos").glob("*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text())["facts"]["run_coding"]["lines"][0]["confidence"] == "high"
    exported = [p.read_text() for p in (tmp_path / "bench/judge").rglob("*") if p.is_file()]
    assert not any(a in text for text in exported for a in ('"i1"', "runs/bench/i1"))
    mid = files[0].stem
    verdict = dict.fromkeys(judge.QUESTIONS, True) | {"invented_facts": False}
    (batch / "grades.json").write_text(json.dumps({mid: verdict}))
    assert judge.import_grades(batch, "test") == 1
    assert json.loads((root / "i1/INV-07/1/judge.json").read_text())["model"] == "test"

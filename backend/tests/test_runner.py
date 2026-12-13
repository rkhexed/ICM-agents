import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from apdesk.arms import icm_runner
from apdesk.evals.score import score

ROOT = Path(__file__).resolve().parents[2]


class StubLLM:
    """Answers each stage with the ground truth, so the test isolates the runner's plumbing."""

    def __init__(self, truth):
        self.truth, self.calls = truth, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, messages, extra_headers, **kw):
        self.calls.append((extra_headers["X-Stage"], messages))
        t = self.truth
        answer = {
            "02_extract": json.dumps(t["fields"]),
            "04_code": json.dumps({"lines": [{"line_no": int(n), "account": a} for n, a in t["gl"].items()]}),
            "05_memo": f"```\nRecommendation: {t['recommendation']}\nMemo body.\n```",
        }[extra_headers["X-Stage"]]
        usage = SimpleNamespace(model_dump=lambda: {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))], usage=usage)


def _run(inv_id, tmp_path):
    truth = json.loads((ROOT / f"data/truth/{inv_id}.json").read_text())
    llm = StubLLM(truth)
    trace = icm_runner.run(ROOT / f"data/invoices/{inv_id}.pdf", tmp_path / "run", llm, "stub")
    return truth, llm, trace


def test_exception_invoice_is_held_not_posted(tmp_path):
    truth, llm, trace = _run("INV-07", tmp_path)
    assert trace["status"] == "held"
    assert [s for s, _ in llm.calls] == ["02_extract", "04_code", "05_memo"]  # three LLM calls, no more
    assert score(trace["result"], truth)["correct"]
    assert not trace["result"]["posted"]


def test_clean_invoice_posts(tmp_path):
    truth, _, trace = _run("INV-01", tmp_path)
    assert trace["status"] == "done" and trace["result"]["posted"]
    assert score(trace["result"], truth)["correct"]


def test_extract_stage_sees_only_what_its_contract_names(tmp_path):
    _, llm, trace = _run("INV-07", tmp_path)
    extract = next(s for s in trace["steps"] if s["stage"] == "02_extract")
    loaded = {f["path"] for f in extract["files"]}
    assert loaded == {"AGENTS.md", "stages/02_extract/CONTEXT.md", "stages/01_intake/output/invoice.txt",
                      "_shared/invoice_schema.md", "runner preamble"}
    prompt = json.dumps(llm.calls[0][1])
    assert "PO-1030" not in prompt and "bill_history" not in prompt


def test_memo_loads_only_the_policy_section_it_names(tmp_path):
    _, llm, trace = _run("INV-07", tmp_path)
    memo = next(s for s in trace["steps"] if s["stage"] == "05_memo")
    assert "_shared/ap_policy.md § Who acts on each exception" in {f["path"] for f in memo["files"]}
    assert all(f["why"] for f in memo["files"])
    prompt = json.dumps(next(m for st, m in llm.calls if st == "05_memo"))
    assert "Who acts on each exception" in prompt and "price_tolerance_pct" not in prompt


def test_edited_output_reruns_only_later_stages(tmp_path):
    truth, llm, trace = _run("INV-07", tmp_path)
    rd = tmp_path / "run"
    coding = json.loads((rd / "stages/04_code/output/coding.json").read_text())
    coding["lines"][1]["account"] = "6610"
    assert icm_runner.edit_output(rd, "04_code", "coding.json", json.dumps(coding), "kaushal") == "pass"
    assert not (rd / "stages/05_memo/output/memo.md").exists()
    assert (rd / "stages/04_code/output/check.md").read_text().startswith("pass\nedited by kaushal")
    assert json.loads((rd / "edits.jsonl").read_text())["author"] == "kaushal"
    llm.calls.clear()
    trace = icm_runner.run(ROOT / "data/invoices/INV-07.pdf", rd, llm, "stub")
    assert [s for s, _ in llm.calls] == ["05_memo"]  # extract and code are not redone
    assert trace["status"] == "held"
    assert json.loads((rd / "stages/04_code/output/coding.json").read_text())["lines"][1]["account"] == "6610"


def test_edit_that_fails_its_check_is_refused(tmp_path):
    _run("INV-07", tmp_path)
    rd = tmp_path / "run"
    before = (rd / "stages/04_code/output/coding.json").read_text()
    bad = json.loads(before)
    bad["lines"][0]["account"] = "9999"
    assert icm_runner.edit_output(rd, "04_code", "coding.json", json.dumps(bad), "kaushal").startswith("fail")
    assert (rd / "stages/04_code/output/coding.json").read_text() == before
    assert (rd / "stages/05_memo/output/memo.md").exists()  # nothing downstream was cleared


def test_only_approved_bills_enter_the_bill_history(tmp_path):
    from apdesk import core
    records = tmp_path / "records"
    shutil.copytree(ROOT / "desk/_shared/records", records)
    n = len(json.loads((records / "bill_history.json").read_text()))

    _run("INV-07", tmp_path / "held")  # held at the gate: the model's coding must not teach later runs
    assert not icm_runner.record_posted(tmp_path / "held/run", records)
    assert len(json.loads((records / "bill_history.json").read_text())) == n

    truth, _, trace = _run("INV-01", tmp_path / "ok")
    assert icm_runner.record_posted(tmp_path / "ok/run", records)
    hist = json.loads((records / "bill_history.json").read_text())
    assert len(hist) == n + 1 and hist[-1]["invoice_number"] == truth["fields"]["invoice_number"]
    # the same invoice sent again is now caught as a duplicate
    recs = core.load_records(tmp_path)  # reads tmp_path/records
    policy = core.read_frontmatter(ROOT / "desk/_shared/ap_policy.md")
    assert "DUPLICATE" in {e["type"] for e in core.match(truth["fields"], recs, policy)["exceptions"]}


def test_old_list_contracts_still_parse_and_missing_inputs_stop_the_stage(tmp_path):
    old = "## Inputs\n- Working (this run): `../02_extract/output/invoice.json`\n- Reference (every run): `x.md`\n"
    assert [i["path"] for i in icm_runner.parse_inputs(old)] == ["../02_extract/output/invoice.json", "x.md"]
    _run("INV-07", tmp_path)
    rd = tmp_path / "run"
    (rd / "stages/03_match/output/exceptions.json").unlink()
    c = icm_runner.parse_contract(rd / "stages/05_memo/CONTEXT.md")
    try:
        icm_runner.run_llm_stage(rd / "stages/05_memo", c, rd, None, "stub")
        raise AssertionError("ran without its inputs")
    except FileNotFoundError as e:
        assert "exceptions.json is missing" in str(e)


def test_lean_variant_sends_only_the_process_steps(tmp_path):
    truth = json.loads((ROOT / "data/truth/INV-07.json").read_text())
    llm = StubLLM(truth)
    trace = icm_runner.run(ROOT / "data/invoices/INV-07.pdf", tmp_path / "run", llm, "stub", lean=True)
    assert trace["status"] == "held" and score(trace["result"], truth)["correct"]
    system, user = llm.calls[0][1][0]["content"], llm.calls[0][1][1]["content"]
    assert "Copy values exactly" in system  # the steps themselves
    assert "AGENTS.md" not in system and "## Inputs" not in system and "## Check" not in system
    assert "invoice_schema.md" in user  # same input files as the full runner

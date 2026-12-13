import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_runner import StubLLM

from apdesk.api import create_app

ROOT = Path(__file__).resolve().parents[2]
BROKEN = set()  # sources whose model calls fail, to test retry


def stub_client(run_id, meta):
    inv = meta["source"].removesuffix(".pdf")
    if inv in BROKEN:
        raise ConnectionError("meter is not running")
    return StubLLM(json.loads((ROOT / f"data/truth/{inv}.json").read_text()))


@pytest.fixture
def env(tmp_path):
    desk = tmp_path / "desk"  # create_app copies desk/ here on first start
    app = create_app(tmp_path / "runs", stub_client, "stub", desk, tmp_path / "hist")
    with TestClient(app) as c:
        yield c, desk


def settle(c, run_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/runs/{run_id}").json()
        if r["status"] not in ("queued", "running"):
            return r
        time.sleep(0.05)
    raise AssertionError("run did not settle")


def add(c, inv):
    r = c.post("/runs", data={"invoice_id": inv, "author": "kaushal"})
    assert r.status_code == 201, r.text
    return settle(c, r.json()["id"])


def test_exception_invoice_waits_for_a_person(env):
    c, _ = env
    r = add(c, "INV-07")
    assert r["status"] == "needs_approval" and r["recommendation"] == "HOLD"
    assert r["exceptions"] == ["PRICE_VARIANCE", "QTY_OVER_RECEIPT"]
    assert [s["stage"] for s in r["trace"]["steps"]][-1] == "05b_approve"
    assert r["trace"]["desk_version"]
    assert c.get(f"/runs/{r['id']}/invoice.pdf").content.startswith(b"%PDF")
    assert [x["id"] for x in c.get("/runs").json()] == [r["id"]]
    # what the clerk sees beside each line: PO price, PO quantity, received; and who acts, from the AP policy
    m, l1 = r["match"], r["match"]["lines"][0]
    assert (l1["po_unit_price"], l1["received"]) == (13.95, 40) and m["po"]["buyer"]
    assert m["routing"]["PRICE_VARIANCE"]["who"] == "the PO's buyer" and m["controller_over"] == 5000
    assert m["price_tolerance_pct"] == 2
    assert r["due_date"] == "2026-12-14"


def test_approval_posts_and_records_the_bill(env):
    c, desk = env
    n = len(json.loads((desk / "_shared/records/bill_history.json").read_text()))
    r = add(c, "INV-01")
    assert r["status"] == "needs_approval" and r["recommendation"] == "APPROVE"
    c.post(f"/runs/{r['id']}/decision", json={"action": "approve", "author": "dana", "note": "ok"})
    r = settle(c, r["id"])
    assert r["status"] == "posted"
    assert r["decisions"][-1]["author"] == "dana"
    assert "bill.json" in r["trace"]["steps"][-1]["outputs"]
    assert len(json.loads((desk / "_shared/records/bill_history.json").read_text())) == n + 1
    committed = (ROOT / "desk/_shared/records/bill_history.json").read_text()
    assert "INV-01" not in committed and r["invoice_number"] not in committed  # the benchmark's desk is untouched
    hist = c.get("/desk/files/_shared/records/bill_history.json/history").json()
    assert hist[0]["author"] == "dana" and hist[0]["note"].startswith("Record ")
    # posting is final
    assert c.post(f"/runs/{r['id']}/decision", json={"action": "hold", "author": "dana"}).status_code == 409
    # the same invoice again is caught as a duplicate
    assert "DUPLICATE" in add(c, "INV-01")["exceptions"]


def test_hold_then_fix_coding_then_decide_again(env):
    c, _ = env
    r = add(c, "INV-07")
    c.post(f"/runs/{r['id']}/decision", json={"action": "hold", "author": "dana", "note": "ask the buyer"})
    r = settle(c, r["id"])
    assert r["status"] == "held" and r["decisions"][-1]["note"] == "ask the buyer"
    assert c.post(f"/runs/{r['id']}/decision", json={"action": "reject", "author": "dana", "note": " "}).status_code == 422
    coding = json.loads(next(s for s in r["trace"]["steps"] if s["stage"] == "04_code")["outputs"]["coding.json"])
    coding["lines"][1]["account"] = "6610"
    e = c.put(f"/runs/{r['id']}/outputs/04_code/coding.json", json={"text": json.dumps(coding), "author": "dana"})
    assert e.status_code == 200, e.text
    r = settle(c, r["id"])
    assert r["status"] == "needs_approval"  # memo rewritten, back at the gate
    assert r["edits"][0]["author"] == "dana" and len(r["decisions"]) == 1  # history is kept
    code = next(s for s in r["trace"]["steps"] if s["stage"] == "04_code")
    assert json.loads(code["outputs"]["coding.json"])["lines"][1]["account"] == "6610"
    bad = c.put(f"/runs/{r['id']}/outputs/04_code/coding.json",
                json={"text": json.dumps(coding).replace("6610", "9999"), "author": "dana"})
    assert bad.status_code == 422


def test_uploads_are_checked(env):
    c, _ = env
    assert c.get("/samples").json()[:2] == ["INV-01", "INV-02"]
    assert c.post("/runs", data={"author": "k"}, files={"file": ("x.pdf", b"hello")}).status_code == 415
    assert c.post("/runs", data={"author": "k", "invoice_id": "../../etc"}).status_code == 422
    pdf = (ROOT / "data/invoices/INV-03.pdf").read_bytes()
    r = c.post("/runs", data={"author": "k"}, files={"file": ("INV-03.pdf", pdf, "application/pdf")})
    assert r.status_code == 201 and settle(c, r.json()["id"])["status"] == "needs_approval"


def test_failed_run_can_be_retried(env):
    c, _ = env
    BROKEN.add("INV-09")
    try:
        r = add(c, "INV-09")
        assert r["status"] == "failed" and "meter is not running" in r["error"]
    finally:
        BROKEN.discard("INV-09")
    assert c.post(f"/runs/{r['id']}/retry").status_code == 200
    assert settle(c, r["id"])["status"] == "needs_approval"


def test_a_stopped_run_can_be_rejected_but_not_approved(env):
    c, _ = env
    BROKEN.add("INV-10")
    try:
        r = add(c, "INV-10")
    finally:
        BROKEN.discard("INV-10")
    d = {"author": "k", "note": "stopped before it was read"}
    assert c.post(f"/runs/{r['id']}/decision", json=d | {"action": "approve"}).status_code == 409
    assert c.post(f"/runs/{r['id']}/decision", json=d | {"action": "reject"}).json()["status"] == "rejected"
    assert c.post(f"/runs/{r['id']}/retry").status_code == 409  # rejected now, not failed


def test_events_stream_stages(env):
    c, _ = env
    r = add(c, "INV-07")
    with c.stream("GET", f"/runs/{r['id']}/events") as s:
        evs = [json.loads(ln[6:]) for ln in s.iter_lines() if ln.startswith("data: ")]
    starts = [e["stage"] for e in evs if e["kind"] == "start"]
    assert starts[:2] == ["01_intake", "02_extract"]
    assert [(e["kind"], e["status"]) for e in evs if e["kind"] == "status"] == [("status", "needs_approval")]


def test_contract_edits_are_versioned_and_reach_the_next_run(env):
    c, desk = env
    rel = "stages/04_code/CONTEXT.md"
    v1 = c.get(f"/desk/files/{rel}").json()["text"]
    first = add(c, "INV-07")["trace"]["desk_version"]
    s = c.put(f"/desk/files/{rel}", json={"text": v1 + "\nNew rule.\n", "author": "dana", "note": "capex rule"})
    assert s.json()["changed"]
    second = add(c, "INV-07")
    assert second["trace"]["desk_version"] == s.json()["commit"] != first
    hist = c.get(f"/desk/files/{rel}/history").json()
    assert [h["author"] for h in hist] == ["dana", "setup"]
    assert c.get(f"/desk/files/{rel}/versions/{hist[1]['commit']}").json()["text"] == v1
    c.post(f"/desk/files/{rel}/restore", json={"commit": hist[1]["commit"], "author": "dana"})
    assert (desk / rel).read_text() == v1
    files = {f["path"]: f for f in c.get("/desk/files").json()}
    assert files[rel]["versions"] == 3 and not files["_tools/match.py"]["editable"]
    assert not any("/output/" in p for p in files)


def test_desk_refuses_scripts_and_paths_outside(env):
    c, _ = env
    assert c.put("/desk/files/_tools/match.py", json={"text": "x", "author": "k"}).status_code == 403
    assert c.get("/desk/files/../.env").status_code == 404
    assert c.get("/desk/files/stages/04_code/output/.gitkeep").status_code == 404


def test_the_live_desk_gets_script_fixes_from_the_repo(tmp_path):
    desk = tmp_path / "desk"
    create_app(tmp_path / "runs", stub_client, "stub", desk, tmp_path / "hist")
    (desk / "_tools/post_bill.py").write_text("# an old copy\n")
    create_app(tmp_path / "runs", stub_client, "stub", desk, tmp_path / "hist")  # the next start
    assert (desk / "_tools/post_bill.py").read_text() == (ROOT / "desk/_tools/post_bill.py").read_text()

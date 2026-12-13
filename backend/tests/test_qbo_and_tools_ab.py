import asyncio
import json
from types import SimpleNamespace

import httpx

from apdesk import qbo
from apdesk.tools_ab import run_ab


def test_client_refreshes_once_saves_the_rotated_token_and_maps_the_bill(tmp_path, monkeypatch):
    for k, v in {"QUICKBOOKS_CLIENT_ID": "id", "QUICKBOOKS_CLIENT_SECRET": "s", "QUICKBOOKS_REALM_ID": "9",
                 "QUICKBOOKS_REFRESH_TOKEN": "r1", "QUICKBOOKS_ENVIRONMENT": "sandbox"}.items():
        monkeypatch.setenv(k, v)
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.url.path.endswith("/tokens/bearer"):
            return httpx.Response(200, json={"access_token": "a1", "refresh_token": "r2", "expires_in": 3600})
        assert req.headers["Authorization"] == "Bearer a1" and req.url.params["minorversion"] == qbo.MINOR_VERSION
        if req.url.path.endswith("/query"):
            assert "O\\'Neil" in req.url.params["query"]  # quotes escaped for QBO's query language
            return httpx.Response(200, json={"QueryResponse": {"Vendor": [{"Id": "56"}]}})
        return httpx.Response(200, json={"Bill": {"Id": "145", **json.loads(req.content)}})

    q = qbo.QBO(transport=httpx.MockTransport(handler), store=tmp_path / "tok.json")
    assert q.find("Vendor", "DisplayName", "O'Neil")["Id"] == "56"
    ids = {"accounts": {"6120": "80", "6410": "81", "6990": "82"}, "vendors": {"V01": "56"}}
    bill = {"VendorRef": "V01", "DocNumber": "X-1", "TxnDate": "2026-11-25",
            "Line": [{"Description": "rod", "Amount": 10.0, "AccountRef": "6120"},
                     {"Description": "Sales tax", "Amount": 0.68, "AccountRef": "sales_tax"}]}
    made = q.create("Bill", qbo.to_qbo_bill(bill, ids))
    assert made["VendorRef"] == {"value": "56"}
    assert [ln["AccountBasedExpenseLineDetail"]["AccountRef"]["value"] for ln in made["Line"]] == ["80", "82"]
    assert sum(r.url.path.endswith("/tokens/bearer") for r in seen) == 1  # the access token is reused
    assert json.loads((tmp_path / "tok.json").read_text())["refresh_token"] == "r2"


def test_cli_tool_runs_only_the_qbo_script():
    assert "only" in run_ab.run_cli("rm -rf /")
    assert "only" in run_ab.run_cli("python -c 'print(1)'")


def test_agent_loop_feeds_tool_results_back_until_the_model_answers():
    replies = iter([
        SimpleNamespace(tool_calls=[SimpleNamespace(id="c1", function=SimpleNamespace(
            name="run", arguments='{"cmd": "python _tools/qbo.py vendor X"}'))]),
        SimpleNamespace(tool_calls=None, content='{"id": "56"}')])
    sent = []

    def create(messages, **kw):
        sent.append([dict(m) for m in messages])
        m = next(replies)
        m.model_dump = lambda **_: {"role": "assistant", "content": getattr(m, "content", None)}
        return SimpleNamespace(choices=[SimpleNamespace(message=m)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    async def call(name, args):
        return '{"Id": "56"}'
    reply, turns = asyncio.run(run_ab.agent("find X", "sys", [run_ab.CLI_TOOL], call, client, "m"))
    assert reply == '{"id": "56"}' and turns == 2
    assert sent[1][-1] == {"role": "tool", "tool_call_id": "c1", "content": '{"Id": "56"}'}


def test_bill_draft_matches_the_invoice_and_names_every_account():
    b = run_ab.draft("AB-1")
    truth = json.loads((qbo.ROOT / "data/truth/INV-15.json").read_text())
    assert round(sum(ln["Amount"] for ln in b["Line"]), 2) == truth["fields"]["total"]
    assert all(ln["AccountName"][:4].isdigit() for ln in b["Line"]) and b["DocNumber"] == "AB-1"

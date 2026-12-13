import json

import httpx
from fastapi.testclient import TestClient

from apdesk.meter import create_app

USAGE = {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280}


def test_meter_logs_provider_usage_and_tags(tmp_path):
    def upstream(req: httpx.Request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": USAGE})

    log = tmp_path / "calls.jsonl"
    app = create_app(httpx.AsyncClient(transport=httpx.MockTransport(upstream), base_url="http://up"), log)
    r = TestClient(app).post("/v1/chat/completions", json={"model": "m", "messages": []},
                             headers={"X-Arm": "i1", "X-Invoice": "INV-07", "X-Rep": "1", "X-Stage": "02_extract"})
    assert r.json()["usage"] == USAGE
    row = json.loads(log.read_text())
    assert row["usage"] == USAGE and row["kind"] == "ok"
    assert (row["arm"], row["invoice"], row["rep"], row["stage"]) == ("i1", "INV-07", "1", "02_extract")


def test_meter_marks_too_large_requests(tmp_path):
    def upstream(req: httpx.Request):
        return httpx.Response(413, json={"error": {"message": "Request too large for model on TPM: Limit 8000"}})

    log = tmp_path / "calls.jsonl"
    app = create_app(httpx.AsyncClient(transport=httpx.MockTransport(upstream), base_url="http://up"), log)
    assert TestClient(app).post("/v1/chat/completions", json={"model": "m"}).status_code == 413
    assert json.loads(log.read_text())["kind"] == "too_large"

"""The measurement instrument: an OpenAI-compatible pass-through to Groq that logs every call.

Every benchmark arm points its client at http://localhost:$METER_PORT/v1 and tags calls with
X-Arm / X-Invoice / X-Rep / X-Stage headers. Each upstream attempt becomes one JSONL row with the
provider's raw `usage`, so hidden framework calls (routers, retries) get counted too.

Run: uv run python -m apdesk.meter
"""

import asyncio
import json
import os
import time
from collections import deque
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

load_dotenv()
ROOT = Path(__file__).resolve().parents[2]
TAGS = ("arm", "invoice", "rep", "stage")


def _today_tokens(log: Path) -> dict[str, int]:
    """Tokens used today per model (Groq's daily quotas are per model)."""
    used: dict[str, int] = {}
    if log.exists():
        today = date.today().isoformat()
        for line in log.read_text().splitlines():
            row = json.loads(line)
            if row["date"] == today and row["usage"]:
                used[row["model"]] = used.get(row["model"], 0) + row["usage"].get("total_tokens", 0)
    return used


def create_app(upstream: httpx.AsyncClient | None = None, log: Path | None = None) -> FastAPI:
    base = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    upstream = upstream or httpx.AsyncClient(
        base_url=base, timeout=120, headers={"Authorization": f"Bearer {os.getenv('GROQ_API_KEY', '')}"})
    log = log or Path(os.getenv("METER_LOG", ROOT / "bench/logs/calls.jsonl"))
    log.parent.mkdir(parents=True, exist_ok=True)
    rpm, tpm = int(os.getenv("METER_RPM", 30)), int(os.getenv("METER_TPM", 8000))
    budget = int(os.getenv("METER_DAILY_TOKEN_BUDGET", 160000))
    window: deque[tuple[float, int]] = deque()  # (time, tokens) of calls in the last 60 s
    state = {"day": date.today().isoformat(), "used": _today_tokens(log)}
    lock = asyncio.Lock()  # one call at a time: the benchmark is sequential and so are free-tier limits
    app = FastAPI()

    def write(row: dict):
        with log.open("a") as f:
            f.write(json.dumps(row) + "\n")

    async def wait_for_window():
        while True:
            now = time.monotonic()
            while window and now - window[0][0] > 60:
                window.popleft()
            # ponytail: assumes the next call is ~tpm/4 tokens; exact pre-counting isn't worth a tokenizer pass
            if len(window) < rpm and sum(t for _, t in window) + tpm // 4 <= tpm:
                return
            await asyncio.sleep(1)

    @app.get("/health")
    async def health():
        return {"ok": True, "day": state["day"], "used_today": state["used"], "daily_budget_per_model": budget}

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        body = await request.json()
        tags = {k: request.headers.get(f"x-{k}") for k in TAGS}
        async with lock:
            if date.today().isoformat() != state["day"]:
                state.update(day=date.today().isoformat(), used={})
            model = body.get("model")
            base_row = {"date": state["day"], "model": body.get("model"), **tags, "request": body}
            if state["used"].get(model, 0) >= budget:
                write({**base_row, "ts": datetime.now(timezone.utc).isoformat(), "kind": "budget_stop",
                       "status": 429, "usage": None, "latency_ms": 0, "response": None})
                return JSONResponse({"error": {"type": "budget_stop", "message": "daily token budget reached"}},
                                    status_code=429)
            for attempt in range(6):
                await wait_for_window()
                t0 = time.monotonic()
                r = await upstream.post("/chat/completions", json=body)
                latency = int((time.monotonic() - t0) * 1000)
                data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text}
                usage = data.get("usage") if r.status_code == 200 else None
                msg = json.dumps(data.get("error", "")).lower()
                too_large = r.status_code == 413 or "too large" in msg or "reduce your message size" in msg
                kind = "ok" if r.status_code == 200 else "too_large" if too_large else \
                    "retry" if r.status_code == 429 else "error"
                write({**base_row, "ts": datetime.now(timezone.utc).isoformat(), "kind": kind, "attempt": attempt,
                       "status": r.status_code, "usage": usage, "latency_ms": latency, "response": data})
                if usage:
                    state["used"][model] = state["used"].get(model, 0) + usage.get("total_tokens", 0)
                    window.append((time.monotonic(), usage.get("total_tokens", 0)))
                if kind != "retry":
                    return JSONResponse(data, status_code=r.status_code)
                await asyncio.sleep(float(r.headers.get("retry-after", 5)))
            return JSONResponse(data, status_code=r.status_code)

    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.getenv("METER_PORT", 8787)))

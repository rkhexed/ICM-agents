"""Live mode: the AP desk as a local web API for the React app.

Runs
  POST /runs                      upload a PDF (file) or pick a sample (invoice_id); queued at once
  GET  /runs                      every run with its status, newest first
  GET  /runs/{id}                 trace, result, decisions and edits
  GET  /runs/{id}/invoice.pdf     the invoice as received
  GET  /samples                   sample invoice ids, for trying the desk
  GET  /runs/{id}/events          server-sent events while it runs
  POST /runs/{id}/decision        approve / hold / reject at the gate; approving resumes to posting
  PUT  /runs/{id}/outputs/{stage}/{name}   edit a stage's output; later stages rerun
  POST /runs/{id}/retry           rerun after a failure (model down, quota, ...)
Desk
  GET  /desk/files                every file with its version count
  GET  /desk/files/{path}         current text
  PUT  /desk/files/{path}         save a new version (markdown only); the next run reads it
  GET  /desk/files/{path}/history
  GET  /desk/files/{path}/versions/{commit}
  POST /desk/files/{path}/restore

Runs execute one at a time on a worker thread, through the meter, so the free-tier limits hold.
Who did what comes from the `author` field: this is a local, single-office tool with no login.

Run: uv run uvicorn apdesk.api:app --port 8010
"""

import asyncio
import json
import os
import queue
import re
import secrets
import shutil
import threading
import time
import traceback
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from apdesk import desk_history
from apdesk.arms import icm_runner
from apdesk.arms.common import DESK, ROOT, meter_client
from apdesk.core import write_atomic

MAX_PDF = 2 * 1024 * 1024
SAMPLES = ROOT / "data/invoices"
DECISIONS = {"approve": "approved", "hold": "held", "reject": "rejected"}


class Decision(BaseModel):
    action: str = Field(pattern="^(approve|hold|reject)$")
    author: str = Field(min_length=1, max_length=80)
    note: str = Field("", max_length=2000)


class Edit(BaseModel):
    text: str = Field(max_length=200_000)
    author: str = Field(min_length=1, max_length=80)
    note: str = Field("", max_length=200)


class Restore(BaseModel):
    commit: str = Field(pattern="^[0-9a-f]{7,40}$")
    author: str = Field(min_length=1, max_length=80)


def default_client(run_id: str, meta: dict):
    return meter_client("live", run_id, 1)


def ensure_meter() -> None:
    """Model calls go through the meter (it holds the key and the free-tier limits). Start it here if it isn't up."""
    port = int(os.getenv("METER_PORT", 8787))
    try:
        httpx.get(f"http://127.0.0.1:{port}/health", timeout=1)
        return  # already running, e.g. the benchmark's own
    except httpx.HTTPError:
        pass
    import uvicorn

    from apdesk import meter
    server = uvicorn.Server(uvicorn.Config(meter.create_app(), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()


# Live mode works on its own copy of the desk, so approvals and contract edits made in the app never
# change the committed desk/ the benchmark runs on. Moving an improvement back into desk/ is a deliberate step.
LIVE_DESK = ROOT / "runs/desk-live"
LIVE_HIST = ROOT / "runs/desk-live.history"


def create_app(runs_root: Path = ROOT / "runs/live", make_client=default_client,
               model: str | None = None, desk: Path = LIVE_DESK, git_dir: Path = LIVE_HIST) -> FastAPI:
    model = model or os.getenv("LIVE_MODEL") or os.getenv("DEV_MODEL")
    if not desk.exists():
        shutil.copytree(DESK, desk, ignore=shutil.ignore_patterns("__pycache__"))
    hist = {"desk": desk, "git_dir": git_dir}
    # Scripts can't be edited from the app, so the repo's are always current: bring fixes into the live copy.
    stale = [f"_tools/{p.name}" for p in (DESK / "_tools").glob("*.py")
             if not (desk / "_tools" / p.name).exists() or (desk / "_tools" / p.name).read_bytes() != p.read_bytes()]
    for rel in stale:
        shutil.copy2(DESK / rel, desk / rel)
    if stale:
        desk_history.commit(stale, "setup", "Update scripts from the repo", **hist)
    runs_root.mkdir(parents=True, exist_ok=True)
    git_lock = threading.Lock()  # the desk history is one git repo; one writer at a time
    jobs: queue.Queue[str] = queue.Queue()
    events: dict[str, list[dict]] = {}
    active: set[str] = set()  # queued or running

    def rdir(run_id: str) -> Path:
        rd = (runs_root / run_id).resolve()
        if rd.parent != runs_root.resolve() or not (rd / "meta.json").exists():
            raise HTTPException(404, "no such run")
        return rd

    def read_json(p: Path, default=None):
        return json.loads(p.read_text()) if p.exists() else default

    def emit(run_id: str, kind: str, data: dict) -> None:
        events.setdefault(run_id, []).append({"kind": kind, "at": time.time(), **data})

    def status(rd: Path) -> str:
        if (rd / "error.txt").exists():  # a person can reject a run that stopped, to clear it from the queue
            return "rejected" if (read_json(rd / "decisions.json") or [{}])[-1].get("action") == "reject" else "failed"
        trace = read_json(rd / "trace.json")
        if rd.name in active:
            return "running" if events.get(rd.name) else "queued"
        if trace is None:
            return "queued"
        s = trace["status"]
        if s == "waiting_for_approval":
            return "needs_approval"
        if s == "done":
            return "posted"
        if s == "held":
            d = (read_json(rd / "decisions.json") or [{}])[-1]
            return DECISIONS.get(d.get("action"), "held")
        return "failed"  # "failed at <stage>": a check failed

    def vendor_name(rd: Path) -> str | None:
        """The vendor master's name when 03_match matched one: what AP staff know the vendor as."""
        vid = (read_json(rd / "stages/03_match/output/exceptions.json") or {}).get("vendor_id")
        return next((v["name"] for v in read_json(rd / "_shared/records/vendors.json", []) if v["id"] == vid), None)

    def due_date(rd: Path, inv: dict) -> str | None:
        """Invoice date plus the vendor's terms ("Net 30") from the vendor master."""
        vid = (read_json(rd / "stages/03_match/output/exceptions.json") or {}).get("vendor_id")
        terms = next((v.get("terms", "") for v in read_json(rd / "_shared/records/vendors.json", []) if v["id"] == vid), "")
        m = re.fullmatch(r"Net (\d+)", terms)
        try:
            return (date.fromisoformat(inv["invoice_date"]) + timedelta(days=int(m[1]))).isoformat() if m else None
        except (KeyError, TypeError, ValueError):
            return None

    def match_view(rd: Path, inv: dict) -> dict:
        """Per line, what the PO and the receiving log say, from this run's copy of the records: the numbers
        03_match compared. Plus who acts on each exception and the controller threshold, from this run's AP policy."""
        recs = rd / "_shared/records"
        po = next((p for p in read_json(recs / "purchase_orders.json", []) if p["po_number"] == inv.get("po_number")), None)
        got: dict[str, float] = {}
        for rc in read_json(recs / "receipts.json", []):
            if po and rc["po_number"] == po["po_number"]:
                for ln in rc["lines"]:
                    got[ln["sku"]] = got.get(ln["sku"], 0) + ln["qty"]
        lines = []
        for ln in inv.get("lines") or []:
            pl = next((x for x in po["lines"] if x["sku"] == ln.get("sku")), None) if po else None
            if pl:
                lines.append({"line_no": ln["line_no"], "po_qty": pl["qty"], "po_unit_price": pl["unit_price"],
                              "received": got.get(ln["sku"], 0)})
        policy = (rd / "_shared/ap_policy.md").read_text() if (rd / "_shared/ap_policy.md").exists() else ""
        over = re.search(r"^controller_approval_over:\s*([\d.]+)", policy, re.M)
        tol = re.search(r"^price_tolerance_pct:\s*([\d.]+)", policy, re.M)
        routing = {m[1]: {"who": m[2].strip(), "what": m[3].strip()}
                   for m in re.finditer(r"^\| ([A-Z_]+) \| [^|]+ \| ([^|]+) \| ([^|]+) \|$", policy, re.M)}
        return {"po": {"buyer": po.get("buyer"), "date": po.get("date")} if po else None, "lines": lines,
                "routing": routing, "controller_over": float(over[1]) if over else None,
                "price_tolerance_pct": float(tol[1]) if tol else None}

    def summary(rd: Path) -> dict:
        trace = read_json(rd / "trace.json") or {}
        res = trace.get("result") or {}
        inv = res.get("invoice") or {}
        return {"id": rd.name, **read_json(rd / "meta.json"), "status": status(rd),
                "invoice_date": inv.get("invoice_date"), "due_date": due_date(rd, inv),
                "vendor": vendor_name(rd) or inv.get("vendor_name"), "invoice_number": inv.get("invoice_number"),
                "total": inv.get("total"), "recommendation": res.get("recommendation"),
                "exceptions": [e["type"] for e in res.get("exceptions") or []],
                "decision": (read_json(rd / "decisions.json") or [None])[-1]}

    def enqueue(run_id: str) -> None:
        active.add(run_id)
        events[run_id] = []
        jobs.put(run_id)

    def work() -> None:
        while True:
            run_id = jobs.get()
            rd = runs_root / run_id
            try:
                (rd / "error.txt").unlink(missing_ok=True)
                meta = read_json(rd / "meta.json")
                trace = icm_runner.run(rd / "inbox/invoice.pdf", rd, make_client(run_id, meta), model, live=True,
                                       on_event=lambda kind, d: emit(run_id, kind, d))
                if trace["status"] == "done" and icm_runner.record_posted(rd, desk / "_shared/records"):
                    with git_lock:
                        desk_history.commit(["_shared/records/bill_history.json"], meta["approved_by"],
                                            f"Record {trace['result']['invoice']['invoice_number']} posted "
                                            f"from run {run_id}", **hist)
            except Exception as e:  # noqa: BLE001 - any failure is shown on the run and can be retried
                (rd / "error.txt").write_text(f"{type(e).__name__}: {e}\n\n{traceback.format_exc()[-3000:]}")
            finally:
                active.discard(run_id)
                emit(run_id, "status", {"status": status(rd)})

    @asynccontextmanager
    async def lifespan(_app):
        if make_client is default_client:
            ensure_meter()
        threading.Thread(target=work, daemon=True).start()
        for rd in sorted(runs_root.iterdir()):  # resume anything a restart interrupted
            if (rd / "meta.json").exists() and status(rd) in ("queued", "running"):
                enqueue(rd.name)
        yield

    app = FastAPI(title="AP desk", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").split(","),
                       allow_methods=["*"], allow_headers=["*"])

    # ---- runs ----
    @app.post("/runs", status_code=201)
    async def create_run(author: str = Form(min_length=1, max_length=80), file: UploadFile | None = File(None),
                         invoice_id: str | None = Form(None)) -> dict:
        if file is not None:
            data = await file.read(MAX_PDF + 1)
            if len(data) > MAX_PDF:
                raise HTTPException(413, "invoice PDFs must be under 2 MB")
            if not data.startswith(b"%PDF"):
                raise HTTPException(415, "that file isn't a PDF")
            source = file.filename or "upload.pdf"
        elif invoice_id and re.fullmatch(r"INV-\d+", invoice_id) and (SAMPLES / f"{invoice_id}.pdf").is_file():
            data, source = (SAMPLES / f"{invoice_id}.pdf").read_bytes(), f"{invoice_id}.pdf"
        else:
            raise HTTPException(422, "send a PDF as file, or a sample invoice_id")
        run_id = time.strftime("R%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        rd = runs_root / run_id
        tmp = runs_root / f".{run_id}.pdf"
        tmp.write_bytes(data)
        with git_lock:
            version = desk_history.snapshot(**hist)
        icm_runner.prepare(tmp, rd, version, desk)
        tmp.unlink()
        write_atomic(rd / "meta.json", json.dumps({"source": source, "added_by": author,
                                                  "added_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                  "model": model}))
        enqueue(run_id)
        return summary(rd)

    @app.get("/samples")
    def samples() -> list[str]:
        """The generated sample invoices, for trying the desk without a real PDF."""
        return sorted(p.stem for p in SAMPLES.glob("INV-*.pdf"))

    @app.get("/runs")
    def list_runs() -> list[dict]:
        return [summary(rd) for rd in sorted(runs_root.iterdir(), reverse=True) if (rd / "meta.json").exists()]

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        rd = rdir(run_id)
        edits = [json.loads(ln) for ln in (rd / "edits.jsonl").read_text().splitlines()] \
            if (rd / "edits.jsonl").exists() else []
        err = rd / "error.txt"
        inv = ((read_json(rd / "trace.json") or {}).get("result") or {}).get("invoice") or {}
        return summary(rd) | {"trace": read_json(rd / "trace.json"), "edits": edits, "match": match_view(rd, inv),
                              "decisions": read_json(rd / "decisions.json", []),
                              "error": err.read_text() if err.exists() else None}

    @app.get("/runs/{run_id}/invoice.pdf")
    def invoice_pdf(run_id: str) -> FileResponse:
        return FileResponse(rdir(run_id) / "inbox/invoice.pdf", media_type="application/pdf")

    @app.get("/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request) -> StreamingResponse:
        rd = rdir(run_id)

        async def stream():
            sent = 0
            while not await request.is_disconnected():
                evs = events.get(run_id, [])
                for ev in evs[sent:]:
                    yield f"data: {json.dumps(ev)}\n\n"
                sent = len(evs)
                if run_id not in active:
                    if not evs or evs[-1]["kind"] != "status":  # a run that finished before this server started
                        yield f"data: {json.dumps({'kind': 'status', 'status': status(rd)})}\n\n"
                    return
                await asyncio.sleep(0.4)
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/runs/{run_id}/decision")
    def decide(run_id: str, d: Decision) -> dict:
        rd = rdir(run_id)
        stopped = (rd / "error.txt").exists()  # never reached the gate: it can only be rejected, or retried
        if status(rd) not in ("needs_approval", "held", "rejected") and not (stopped and d.action == "reject"):
            raise HTTPException(409, f"can't {d.action} a run that is {status(rd)}")
        if stopped and d.action != "reject":
            raise HTTPException(409, "this run stopped before the memo: retry it first")
        if d.action != "approve" and not d.note.strip():
            raise HTTPException(422, f"say why you {d.action} it: the note is what the next person reads")
        log = read_json(rd / "decisions.json", [])
        log.append(d.model_dump() | {"at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        write_atomic(rd / "decisions.json", json.dumps(log, indent=1))
        if stopped:
            return summary(rd)
        first = "approved" if d.action == "approve" else f"{DECISIONS[d.action]}: {d.note or 'no note'}"
        (rd / "stages/05b_approve/output/decision.md").write_text(f"{first}\nby {d.author}\n")
        if d.action == "approve":
            write_atomic(rd / "meta.json", json.dumps(read_json(rd / "meta.json") | {"approved_by": d.author}))
        enqueue(run_id)  # the gate reads decision.md: approved goes on to 06_post, anything else stops
        return summary(rd)

    @app.put("/runs/{run_id}/outputs/{stage}/{name}")
    def edit_output(run_id: str, stage: str, name: str, e: Edit) -> dict:
        rd = rdir(run_id)
        if status(rd) in ("posted", "queued", "running"):
            raise HTTPException(409, f"can't edit a run that is {status(rd)}")
        if not (rd / "stages" / stage).is_dir() or "/" in name or name in ("check.md", "decision.md"):
            raise HTTPException(404, "no such output")
        try:
            verdict = icm_runner.edit_output(rd, stage, name, e.text, e.author)
        except ValueError as err:
            raise HTTPException(404, str(err)) from err
        if verdict != "pass":
            raise HTTPException(422, f"the {stage} check refused the edit: {verdict}")
        enqueue(run_id)
        return summary(rd)

    @app.post("/runs/{run_id}/retry")
    def retry(run_id: str) -> dict:
        rd = rdir(run_id)
        if status(rd) != "failed":
            raise HTTPException(409, "only a failed run can be retried")
        trace = read_json(rd / "trace.json")
        if trace and trace["status"].startswith("failed at "):  # a check failed: redo that stage
            for f in (rd / "stages" / trace["status"][10:] / "output").glob("*"):
                f.unlink()
        enqueue(run_id)
        return summary(rd)

    # ---- desk ----
    def dpath(path: str, editable: bool = False) -> Path:
        p = (desk / path).resolve()
        if desk.resolve() not in p.parents or not p.is_file() or any(x.startswith(".") for x in Path(path).parts):
            raise HTTPException(404, "no such desk file")
        if "/output/" in f"/{path}" or path.startswith("inbox/"):
            raise HTTPException(404, "run files live in runs, not the desk")
        if editable and p.suffix != ".md":
            raise HTTPException(403, "only markdown is edited here; scripts and records change through review")
        return p

    @app.get("/desk/files")
    def desk_files() -> list[dict]:
        with git_lock:
            counts = desk_history.version_counts(**hist)
        files = sorted(p.relative_to(desk).as_posix() for p in desk.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts and p.name != ".gitkeep"
                       and "output" not in p.parts and p.parts[len(desk.parts)] != "inbox")
        return [{"path": f, "versions": counts.get(f, 0), "editable": f.endswith(".md")} for f in files]

    @app.get("/desk/files/{path:path}/history")
    def file_history(path: str) -> list[dict]:
        dpath(path)
        with git_lock:
            return desk_history.history(path, **hist)

    @app.get("/desk/files/{path:path}/versions/{commit}")
    def file_version(path: str, commit: str) -> dict:
        dpath(path)
        with git_lock:
            try:
                return {"path": path, "commit": commit, "text": desk_history.read(path, commit, **hist)}
            except RuntimeError as err:
                raise HTTPException(404, "no such version") from err

    @app.post("/desk/files/{path:path}/restore")
    def file_restore(path: str, r: Restore) -> dict:
        dpath(path, editable=True)
        with git_lock:
            try:
                c = desk_history.restore(path, r.commit, r.author, **hist)
            except RuntimeError as err:
                raise HTTPException(404, "no such version") from err
        return {"path": path, "commit": c, "text": dpath(path).read_text()}

    @app.get("/desk/files/{path:path}")
    def file_text(path: str) -> dict:
        return {"path": path, "text": dpath(path).read_text()}

    @app.put("/desk/files/{path:path}")
    def file_save(path: str, e: Edit) -> dict:
        dpath(path, editable=True)
        with git_lock:
            c = desk_history.save(path, e.text, e.author, e.note or f"Edit {path}", **hist)
        return {"path": path, "commit": c, "changed": c is not None}

    return app


app = create_app()

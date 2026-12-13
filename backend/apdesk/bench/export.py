"""Static replay data for the frontend: recorded ICM-runner runs, served as the live API's own responses.

  uv run python -m apdesk.bench.export        # -> frontend/public/data/api/ and data/compare/

Each sample invoice uses its benchmark run on the bench model when one exists, else its dev-model run.
Every model output is as recorded. The human side is staged: a fictional AP clerk approved three clean
bills, held one and rejected the duplicate; every other invoice waits at the approval gate.
The frontend reads these files when no API answers (a static host), with approving and editing switched off.

data/compare/ holds, per invoice, every benchmark cell of the four arms: its score, each model call from the
meter log, what its largest call read, and for the default agent the tools it called. No prompts or replies.
"""

import json
import re
import shutil
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from apdesk import desk_history
from apdesk.api import create_app
from apdesk.arms.common import ROOT

OUT = ROOT / "frontend/public/data/api"
CMP = ROOT / "frontend/public/data/compare"
ARMS = ["i1", "g1", "m", "g2"]
SCORE = ["fields_ok", "exceptions_exact", "exc_fp", "exc_fn", "gl_ok", "recommendation_ok", "judge_ok",
         "posted_wrongly", "correct"]
CLERK = "Jordan Pike"
POSTED = {"INV-01", "INV-02", "INV-03"}
STOPPED = {"INV-04": ("hold", "Asked the buyer whether the new price was agreed."),
           "INV-06": ("reject", "Duplicate of the October bill.")}


def clear(d: Path) -> None:
    """Empty d but keep the folder itself, so a running dev server keeps watching it."""
    d.mkdir(parents=True, exist_ok=True)
    for p in d.iterdir():
        shutil.rmtree(p) if p.is_dir() else p.unlink()


def pick(inv: str) -> Path | None:
    """The first finished benchmark run of the ICM runner, else the dev-model run."""
    for rd in sorted((ROOT / "runs/bench/i1" / inv).glob("*")):
        t = json.loads((rd / "trace.json").read_text()) if (rd / "trace.json").exists() else None
        if t and t["result"].get("memo") and t["status"] in ("done", "held", "waiting_for_approval"):
            return rd
    rd = ROOT / "runs/i1" / inv / "1"
    return rd if (rd / "trace.json").exists() else None


def stage(src: Path, rd: Path, inv: str, k: int, version: str) -> None:
    """Copy a recorded run and set its human side: approved and posted, held, rejected, or waiting."""
    shutil.copytree(src, rd, ignore=shutil.ignore_patterns("cell.json", "__pycache__"))
    t = json.loads((rd / "trace.json").read_text())
    t["desk_version"] = version
    at = f"2026-12-11T{8 + k // 4:02d}:{(k * 13) % 60:02d}:00"
    meta = {"source": f"{inv}.pdf", "added_by": "intake mailbox" if k % 3 else CLERK, "added_at": at,
            "model": t["model"]}
    gate = rd / "stages/05b_approve/output/decision.md"
    dec = []
    if inv in POSTED:
        dec = [{"action": "approve", "author": CLERK, "note": "", "at": at[:-5] + "40:00"}]
        meta["approved_by"] = CLERK
        t["status"] = "done"
    else:  # stop before posting
        shutil.rmtree(rd / "stages/06_post/output", ignore_errors=True)
        (rd / "stages/06_post/output").mkdir()
        t["steps"] = [s for s in t["steps"] if s["stage"] != "06_post"]
        if inv in STOPPED:
            action, note = STOPPED[inv]
            dec = [{"action": action, "author": CLERK, "note": note, "at": at[:-5] + "35:00"}]
            gate.write_text(f"{'held' if action == 'hold' else 'rejected'}: {note}\nby {CLERK}\n")
            t["status"] = "held"
        else:
            gate.unlink(missing_ok=True)
            t["steps"] = [s for s in t["steps"] if s["stage"] != "05b_approve"]
            t["status"] = "waiting_for_approval"
    t["result"]["posted"] = inv in POSTED
    (rd / "trace.json").write_text(json.dumps(t, indent=1))
    (rd / "meta.json").write_text(json.dumps(meta))
    if dec:
        (rd / "decisions.json").write_text(json.dumps(dec))


def stopped(status: str) -> str | None:
    """Why a cell ended early, in a sentence."""
    if status == "done" or status == "held":
        return None
    if "post_bill" in status and "tool_use_failed" in status or "post_bill did not match" in status:
        return "It tried to post the bill; Groq refused the call because the arguments were malformed."
    if "Tool choice is required" in status:
        return "Groq refused the call: the agent had to call a tool and didn't."
    if "Tool call validation failed" in status:
        return "Groq refused a malformed tool call."
    if "413" in status or "too_large" in status:
        return "The request was over the free tier's 8,000 tokens-per-minute limit."
    return status[:200]


def cells_for(invoice: str, calls: dict) -> dict:
    out = {}
    for arm in ARMS:
        for rd in sorted((ROOT / "runs/bench" / arm / invoice).glob("*")):
            if not (rd / "cell.json").exists():
                continue
            cell, trace = json.loads((rd / "cell.json").read_text()), json.loads((rd / "trace.json").read_text())
            mine = [d for d in calls.get((arm, invoice, cell["rep"]), []) if cell["start"] <= d["ts"] <= cell["end"]]
            row, tools, attempt = [], [], None
            for d in mine:
                u = d.get("usage") or {}
                msg = ((d.get("response") or {}).get("choices") or [{}])[0].get("message") or {}
                names = [t["function"]["name"] for t in msg.get("tool_calls") or []]
                fg = ((d.get("response") or {}).get("error") or {}).get("failed_generation")
                if fg:
                    try:
                        g = json.loads(fg)
                        names = [g["name"]]
                        args = g.get("arguments") or {}
                        bill = args.get("bill_json") if isinstance(args, dict) else None
                        attempt = {"tool": g["name"], "memo": (bill or {}).get("memo") if isinstance(bill, dict) else None}
                    except (ValueError, KeyError, TypeError):
                        pass
                tools += names
                if d["kind"] == "too_large":  # no usage: take the requested size from the 413 (not the message, which names the account)
                    m = re.search(r"Requested (\d+)", json.dumps(d.get("response")))
                    u = {"prompt_tokens": int(m[1])} if m else {}
                row.append({"stage": d["stage"], "prompt": u.get("prompt_tokens", 0),
                            "completion": u.get("completion_tokens", 0), "ms": d.get("latency_ms"),
                            "kind": d["kind"], "tools": names})
            steps = [s for s in trace.get("steps", []) if s.get("files")]
            big = max(steps, key=lambda s: sum(f["tokens"] for f in s["files"]), default=None)
            res = trace.get("result") or {}
            out.setdefault(arm, []).append({
                "rep": cell["rep"], "wall_ms": cell["wall_ms"], "usage": cell["usage"],
                "score": {k: cell["score"].get(k) for k in SCORE}, "stopped": stopped(cell["status"]),
                "calls": row, "tools": tools if arm == "g2" else [], "attempt": attempt,
                "read": {"stage": big["stage"], "files": big["files"]} if big else None,
                "answer": {"recommendation": res.get("recommendation"),
                           "exceptions": [e.get("type") for e in res.get("exceptions") or []]}})
    return out


def export_compare() -> None:
    calls: dict = {}
    for ln in (ROOT / "bench/logs/calls.jsonl").open():
        d = json.loads(ln)
        if (d.get("arm") in ARMS and d.get("model", "").endswith("120b") and d.get("kind") in ("ok", "error", "too_large")
                and str(d.get("rep")).isdigit()):  # one early row has a garbled rep header
            calls.setdefault((d["arm"], d["invoice"], int(d["rep"])), []).append(d)
    clear(CMP)
    index = []
    for tp in sorted((ROOT / "data/truth").glob("INV-*.json")):
        truth = json.loads(tp.read_text())
        inv = truth["invoice_id"]
        arms = cells_for(inv, calls)
        if not arms:
            continue
        t = {"scenario": truth["scenario"], "injection": truth.get("injection", False),
             "exceptions": [e["type"] for e in truth["exceptions"]], "recommendation": truth["recommendation"],
             "vendor": truth["fields"]["vendor_name"], "total": truth["fields"]["total"]}
        (CMP / f"{inv}.json").write_text(json.dumps({"invoice": inv, "truth": t, "arms": arms}))
        index.append({"invoice": inv, **t, "arms": {a: len(c) for a, c in arms.items()}})
    (CMP / "index.json").write_text(json.dumps(index))
    print(f"{len(index)} invoices compared -> {CMP.relative_to(ROOT)}")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        app = create_app(tmp / "runs", lambda *_: None, "recorded", tmp / "desk", tmp / "hist")  # no worker: lifespan never runs
        version = desk_history.snapshot(desk=tmp / "desk", git_dir=tmp / "hist")
        invs = sorted(p.stem for p in (ROOT / "data/invoices").glob("INV-*.pdf"))
        for k, inv in enumerate(invs):
            if src := pick(inv):
                stage(src, tmp / "runs" / f"R20261211-{8 + k // 4:02d}{(k * 13) % 60:02d}00-{k:04x}", inv, k, version)

        c = TestClient(app)
        clear(OUT)

        def dump(path: str):
            r = c.get(path)
            r.raise_for_status()
            f = OUT / (path.lstrip("/") + ("" if path.endswith(".pdf") else ".json"))
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(r.content)
            return r

        runs = dump("/runs").json()
        dump("/samples")
        for r in runs:
            dump(f"/runs/{r['id']}")
            dump(f"/runs/{r['id']}/invoice.pdf")
        for f in dump("/desk/files").json():
            dump(f"/desk/files/{f['path']}")
            for v in dump(f"/desk/files/{f['path']}/history").json():
                dump(f"/desk/files/{f['path']}/versions/{v['commit']}")
        for f in ("bench-summary.json", "tools-summary.json"):  # the landing's and the results page's numbers
            if (ROOT / "bench/results" / f).exists():
                shutil.copy(ROOT / "bench/results" / f, OUT.parent / f)
        models = sorted({r["model"] for r in runs})
        print(f"{len(runs)} runs ({', '.join(models)}) -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
    export_compare()

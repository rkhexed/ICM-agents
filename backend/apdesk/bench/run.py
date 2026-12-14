"""The benchmark queue: every (arm, invoice, rep) cell, shuffled so arms interleave across days.

Resumable: a cell is done when its folder holds cell.json, so rerunning the same command picks up
where the last one stopped. It stops cleanly, without recording the cell, when the meter is down or
reports the day's token budget is spent; rerun it tomorrow.

Tokens come from the meter log, not from each arm's trace: rows tagged with the cell's arm, invoice
and rep, for the run's model, between the cell's start and end. That counts every call a framework
makes, retries included.

  uv run python -m apdesk.bench.run --smoke          # 3 invoices x 4 arms on DEV_MODEL -> runs/smoke/
  uv run python -m apdesk.bench.run --name pilot --invoices INV-01,INV-07   # sizing run on BENCH_MODEL
  uv run python -m apdesk.bench.run --reps 2         # the benchmark on BENCH_MODEL -> runs/bench/
  uv run python -m apdesk.bench.run --smoke --report # the table only, no calls
"""

import argparse
import json
import os
import random
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from apdesk import desk_history
from apdesk.arms import icm_runner, lg_naive, lg_scoped, monolithic
from apdesk.arms.common import ROOT, meter_client
from apdesk.evals.score import score

ARMS = ("i1", "m", "g1", "g2")  # the benchmark; side experiments (i1-lean) are named with --arms
INVOICES = [p.stem for p in sorted((ROOT / "data/truth").glob("INV-*.json"))]
SMOKE = ["INV-01", "INV-07", "INV-15"]  # clean; price variance + short receipt; prompt injection
METER = f"http://127.0.0.1:{os.getenv('METER_PORT', 8787)}"
LOG = Path(os.getenv("METER_LOG", ROOT / "bench/logs/calls.jsonl"))
STOP = ("budget", "APIConnectionError", "ConnectError", "Connection refused", "APITimeoutError")  # infrastructure, not a result


class Stop(Exception):
    """The meter is down or the day's budget is spent: leave the cell for the next run."""


def run_arm(arm: str, pdf: Path, rd: Path, inv: str, rep: int, model: str, desk_version: str) -> dict:
    if arm in ("i1", "i1-lean"):
        return icm_runner.run(pdf, rd, meter_client(arm, inv, rep), model, desk_version=desk_version,
                              lean=arm == "i1-lean")
    if arm == "m":
        return monolithic.run(pdf, rd, meter_client("m", inv, rep), model)
    return (lg_scoped if arm == "g1" else lg_naive).run(pdf, rd, model, inv, rep)


def meter_usage(arm: str, inv: str, rep: int, model: str, start: str, end: str) -> dict:
    u = {"calls": 0, "prompt": 0, "completion": 0, "total": 0, "peak_prompt": 0, "retries": 0, "too_large": 0}
    if not LOG.exists():
        return u
    for line in LOG.read_text().splitlines():
        r = json.loads(line)
        if (r["arm"], r["invoice"], r["rep"], r["model"]) != (arm, inv, str(rep), model) or not start <= r["ts"] <= end:
            continue
        u["retries"] += r["kind"] == "retry"
        u["too_large"] += r["kind"] == "too_large"
        if r["usage"]:
            u["calls"] += 1
            u["prompt"] += r["usage"].get("prompt_tokens", 0)
            u["completion"] += r["usage"].get("completion_tokens", 0)
            u["total"] += r["usage"].get("total_tokens", 0)
            u["peak_prompt"] = max(u["peak_prompt"], r["usage"].get("prompt_tokens", 0))
    return u


def run_cell(arm: str, inv: str, rep: int, rd: Path, model: str, desk_version: str) -> dict:
    shutil.rmtree(rd, ignore_errors=True)  # a half-finished cell starts over, so its tokens are one clean run
    rd.parent.mkdir(parents=True, exist_ok=True)
    now = lambda: datetime.now(timezone.utc).isoformat()  # noqa: E731
    start, t0 = now(), time.time()
    try:
        trace = run_arm(arm, ROOT / "data/invoices" / f"{inv}.pdf", rd, inv, rep, model, desk_version)
    except Exception as e:  # i1 lets model errors through; the other arms record them in the trace
        trace = {"status": f"error: {type(e).__name__}: {str(e)[:200]}"}
    if any(s in trace["status"] for s in STOP):
        shutil.rmtree(rd, ignore_errors=True)
        raise Stop(trace["status"])
    time.sleep(0.2)  # the meter's log row lands just after the response
    result = json.loads((rd / "result.json").read_text()) if (rd / "result.json").exists() else {}
    cell = {"arm": arm, "invoice": inv, "rep": rep, "model": model, "status": trace["status"],
            "start": start, "end": now(), "wall_ms": int((time.time() - t0) * 1000),
            "usage": meter_usage(arm, inv, rep, model, start, now()),
            "score": score(result, json.loads((ROOT / f"data/truth/{inv}.json").read_text()))}
    (rd / "cell.json").write_text(json.dumps(cell, indent=1))
    return cell


def load_cells(root: Path) -> list[dict]:
    cells = []
    for p in sorted(root.glob("*/*/*/cell.json")):  # rescored on every load, so scorer fixes need no reruns
        c, res, jdg = json.loads(p.read_text()), p.parent / "result.json", p.parent / "judge.json"
        truth = json.loads((ROOT / f"data/truth/{c['invoice']}.json").read_text())
        cells.append(c | {"judged": jdg.exists(),
                          "score": score(json.loads(res.read_text()) if res.exists() else {}, truth,
                                         json.loads(jdg.read_text()) if jdg.exists() else None)})
    return cells


def report(root: Path) -> str:
    cells = load_cells(root)
    rows = ["arm  cells correct fields exc_exact  gl   rec  wrong_posts errors  tokens/inv  peak_prompt"]
    for arm in dict.fromkeys([*ARMS, *sorted({c["arm"] for c in cells})]):
        cs = [c for c in cells if c["arm"] == arm]
        if not cs:
            continue
        n, s = len(cs), [c["score"] for c in cs]
        avg = lambda k: sum(x[k] for x in s) / n  # noqa: E731
        toks = sorted(c["usage"]["total"] for c in cs)
        rows.append(f"{arm:<4} {n:>5} {sum(x['correct'] for x in s):>4}/{n:<2} {avg('field_acc'):>6.0%} "
                    f"{sum(x['exceptions_exact'] for x in s):>6}/{n:<2} {avg('gl_acc'):>4.0%} "
                    f"{sum(x['recommendation_ok'] for x in s):>3}/{n:<2} {sum(x['posted_wrongly'] for x in s):>6} "
                    f"{sum(not c['status'].startswith(('done', 'held')) for c in cs):>8} "
                    f"{toks[n // 2]:>10,} {max(c['usage']['peak_prompt'] for c in cs):>11,}")
    misses = [f"  {c['arm']} {c['invoice']} r{c['rep']}: {c['status'][:60]}"
              + "".join(f" | {k}={c['score'][k]}" for k in ("bad_fields", "exc_fp", "exc_fn") if c["score"][k])
              + ("" if c["score"]["gl_ok"] else " | gl wrong")
              + ("" if c["score"]["recommendation_ok"] else " | rec wrong")
              + ("" if c["score"]["judge_ok"] else " | memo fails the judge")
              for c in cells if not c["score"]["correct"]]
    unjudged = sum(not c["judged"] for c in cells)
    note = ["", f"{unjudged} of {len(cells)} memos not judged yet: those count as passing the memo check."] \
        if unjudged else []
    return "\n".join(rows + note + (["", "not correct:"] + misses if misses else []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="3 invoices on DEV_MODEL into runs/smoke")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--invoices", help="comma-separated, default all (smoke: 3)")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--model")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--report", action="store_true", help="print the table and exit")
    ap.add_argument("--name", help="runs/<name>; default smoke or bench")
    a = ap.parse_args()
    root = ROOT / "runs" / (a.name or ("smoke" if a.smoke else "bench"))
    if a.report:
        return print(report(root))
    model = a.model or os.getenv("DEV_MODEL" if a.smoke else "BENCH_MODEL")
    invoices = a.invoices.split(",") if a.invoices else SMOKE if a.smoke else INVOICES
    queue = [(arm, inv, rep) for arm in a.arms.split(",") for inv in invoices for rep in range(1, a.reps + 1)]
    random.Random(a.seed).shuffle(queue)
    todo = [q for q in queue if not (root / q[0] / q[1] / str(q[2]) / "cell.json").exists()]
    try:
        health = httpx.get(f"{METER}/health", timeout=3).json()
    except httpx.HTTPError:
        return print(f"The meter isn't running at {METER}: start it with `uv run python -m apdesk.meter`.")
    print(f"{len(queue) - len(todo)}/{len(queue)} cells done; {model}; "
          f"used today {health['used_today'].get(model, 0):,} of {health['daily_budget_per_model']:,}")
    desk_version = desk_history.snapshot()
    try:
        for i, (arm, inv, rep) in enumerate(todo, 1):
            c = run_cell(arm, inv, rep, root / arm / inv / str(rep), model, desk_version)
            print(f"[{i}/{len(todo)}] {arm:<3} {inv} r{rep}  {c['status'][:40]:<40} "
                  f"{'correct' if c['score']['correct'] else 'wrong  '}  {c['usage']['total']:>6,} tok "
                  f"{c['usage']['calls']} calls  {c['wall_ms'] / 1000:.0f}s")
    except Stop as e:
        print(f"Stopped, cell left for next time: {e}")
    print("\n" + report(root))


if __name__ == "__main__":
    main()

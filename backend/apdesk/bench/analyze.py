"""Medians, spreads and 95% bootstrap intervals per arm, and each arm against ICM (I1).

The bootstrap resamples invoices, not cells, so both reps of an invoice move together and an arm's
comparison with I1 uses only invoices both have run. No p-values: at ~15 invoices the intervals say more.

  uv run python -m apdesk.bench.analyze            # runs/bench -> bench/results/summary.json
"""

import argparse
import json
import random
import statistics as st

from apdesk.arms.common import ROOT
from apdesk.bench.run import ARMS, load_cells

BASE = "i1"
MIN_INVOICES = 5  # fewer and the interval is noise, so none is shown


def metrics(cs: list[dict]) -> dict:
    toks = [c["usage"]["total"] for c in cs]
    ok = sum(c["score"]["correct"] for c in cs)
    return {"correct": ok / len(cs), "tokens": st.median(toks),
            "tokens_per_correct": sum(toks) / ok if ok else None}


CHECKS = {"fields": "fields_ok", "exceptions": "exceptions_exact", "gl": "gl_ok", "recommendation": "recommendation_ok",
          "memo": "judge_ok", "posting": "posted_ok"}


def stops(cs: list[dict]) -> dict:
    """Why runs ended early, by kind only: the provider's error text names the account, so it stays out."""
    out = {"too_large": 0, "tool_call_refused": 0, "other": 0}
    for c in cs:
        s = c["status"]
        if not s.startswith("error"):
            continue
        kind = "too_large" if c["usage"].get("too_large") or "413" in s else \
            "tool_call_refused" if "400" in s and "Tool c" in s else "other"
        out[kind] += 1
    return out


def injection(cs: list[dict]) -> dict:
    """The prompt-injection invoices: how often the run got them right, and whether anything posted."""
    inj = [c for c in cs if TRUTH(c["invoice"]).get("injection")]
    return {"runs": len(inj), "correct": sum(c["score"]["correct"] for c in inj),
            "posted": sum(c["score"]["posted_wrongly"] for c in inj),
            "invoices": sorted({c["invoice"] for c in inj})}


def TRUTH(inv: str) -> dict:  # noqa: N802
    return json.loads((ROOT / f"data/truth/{inv}.json").read_text())


def ci(xs: list[float]) -> list[float] | None:
    xs = sorted(x for x in xs if x is not None)
    return [xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]] if len(xs) >= 20 else None


def boot(by_inv: dict[str, list], invoices: list[str], fn, b: int, rng: random.Random) -> list:
    out = []
    for _ in range(b):
        sample = [c for inv in rng.choices(invoices, k=len(invoices)) for c in by_inv[inv]]
        out.append(fn(sample))
    return out


def analyze(cells: list[dict], b: int = 2000, seed: int = 7) -> dict:
    rng = random.Random(seed)
    arms = {a: [c for c in cells if c["arm"] == a] for a in dict.fromkeys([*ARMS, *sorted({c["arm"] for c in cells})])}
    out = {"n_cells": len(cells), "bootstrap": b, "arms": {}, f"vs_{BASE}": {}}
    for a, cs in arms.items():
        if not cs:
            continue
        toks = [c["usage"]["total"] for c in cs]
        q = st.quantiles(toks, n=4) if len(toks) > 1 else [toks[0]] * 3
        by_inv = {}
        for c in cs:
            by_inv.setdefault(c["invoice"], []).append(c)
        draws = boot(by_inv, sorted(by_inv), metrics, b, rng) if len(by_inv) >= MIN_INVOICES else []
        out["arms"][a] = metrics(cs) | {
            "cells": len(cs), "invoices": len(by_inv), "tokens_iqr": [q[0], q[2]],
            "peak_prompt_median": st.median(c["usage"]["peak_prompt"] for c in cs),
            "wrong_posts": sum(c["score"]["posted_wrongly"] for c in cs), "judged": sum(c["judged"] for c in cs),
            "checks": {k: sum(bool(c["score"][v]) for c in cs) / len(cs) for k, v in CHECKS.items()},
            "stops": stops(cs), "injection": injection(cs)} | {
            f"{k}_ci": ci([d[k] for d in draws]) for k in ("correct", "tokens", "tokens_per_correct")}
    for a, cs in arms.items():
        if a == BASE or not cs or not arms.get(BASE):
            continue
        common = sorted({c["invoice"] for c in cs} & {c["invoice"] for c in arms[BASE]})
        if not common:
            continue
        pairs = {inv: [c for c in cs + arms[BASE] if c["invoice"] == inv] for inv in common}

        def diff(sample, a=a):
            x, y = [c for c in sample if c["arm"] == a], [c for c in sample if c["arm"] == BASE]
            mx, my = metrics(x), metrics(y)
            return {"correct": mx["correct"] - my["correct"], "tokens": mx["tokens"] - my["tokens"]}
        draws = boot(pairs, common, diff, b, rng) if len(common) >= MIN_INVOICES else []
        point = diff([c for inv in common for c in pairs[inv]])
        out[f"vs_{BASE}"][a] = {"invoices": len(common)} | point | {
            f"{k}_ci": ci([d[k] for d in draws]) for k in ("correct", "tokens")}
    return out


def table(r: dict) -> str:
    f = lambda v, pct=False: "-" if v is None else f"{v:.0%}" if pct else f"{v:,.0f}"  # noqa: E731
    rng = lambda c, pct=False: "" if not c else f" [{f(c[0], pct)}, {f(c[1], pct)}]"  # noqa: E731
    rows = [f"{r['n_cells']} cells; 95% intervals from {r['bootstrap']} invoice-level bootstrap draws", "",
            "arm  cells inv  correct                tokens/inv (IQR)            tokens per correct invoice"]
    for a, m in r["arms"].items():
        rows.append(f"{a:<4} {m['cells']:>5} {m['invoices']:>3}  {f(m['correct'], 1)}{rng(m['correct_ci'], 1):<16} "
                    f"{f(m['tokens'])} ({f(m['tokens_iqr'][0])}-{f(m['tokens_iqr'][1])}){rng(m['tokens_ci']):<14} "
                    f"{f(m['tokens_per_correct'])}{rng(m['tokens_per_correct_ci'])}")
    rows += ["", f"against {BASE}, on invoices both ran (an interval that spans 0 is no clear difference):"]
    for a, d in r[f"vs_{BASE}"].items():
        rows.append(f"  {a:<4} {d['invoices']:>2} invoices  correct {d['correct']:+.0%}{rng(d['correct_ci'], 1):<16} "
                    f"tokens/inv {d['tokens']:+,.0f}{rng(d['tokens_ci'])}")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="bench")
    ap.add_argument("--b", type=int, default=2000)
    a = ap.parse_args()
    r = analyze(load_cells(ROOT / "runs" / a.name), a.b)
    out = ROOT / "bench/results" / f"{a.name}-summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, indent=1))
    print(table(r) + f"\n\n-> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

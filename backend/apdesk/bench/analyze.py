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
            "wrong_posts": sum(c["score"]["posted_wrongly"] for c in cs)} | {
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

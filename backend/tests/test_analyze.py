from apdesk.bench.analyze import analyze


def cell(arm, inv, rep, correct, total):
    return {"arm": arm, "invoice": inv, "rep": rep, "usage": {"total": total, "peak_prompt": total // 3},
            "score": {"correct": correct, "posted_wrongly": False}}


def test_bootstrap_pairs_arms_by_invoice():
    invs = [f"INV-{i:02}" for i in range(1, 9)]
    cells = [cell("i1", inv, r, True, 5000 + 10 * i) for i, inv in enumerate(invs) for r in (1, 2)]
    cells += [cell("g1", inv, r, i % 2 == 0, 3000) for i, inv in enumerate(invs) for r in (1, 2)]
    r = analyze(cells, b=500)
    assert r["arms"]["i1"]["correct"] == 1 and r["arms"]["g1"]["correct"] == 0.5
    d = r["vs_i1"]["g1"]
    assert d["invoices"] == 8 and d["correct"] == -0.5 and d["tokens"] < 0
    lo, hi = d["correct_ci"]
    assert lo <= -0.5 <= hi < 0  # a real gap: the interval sits below zero
    assert r["arms"]["g1"]["tokens_per_correct"] == 6000  # 16 cells x 3,000 tokens / 8 correct

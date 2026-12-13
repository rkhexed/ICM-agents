from apdesk.bench.analyze import analyze


def cell(arm, inv, rep, correct, total, status="done", too_large=0):
    checks = dict.fromkeys(("fields_ok", "exceptions_exact", "gl_ok", "recommendation_ok", "judge_ok", "posted_ok"),
                           correct)
    return {"arm": arm, "invoice": inv, "rep": rep, "status": status, "judged": False,
            "usage": {"total": total, "peak_prompt": total // 3, "too_large": too_large},
            "score": checks | {"correct": correct, "posted_wrongly": False}}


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


def test_stops_are_counted_by_kind_without_the_error_text():
    cells = [cell("m", "INV-02", 1, False, 0, "error: APIStatusError: Error code: 413 - org_x", too_large=1),
             cell("g2", "INV-05", 1, False, 900, "error: OpenAIInvalidRequestError: Error code: 400 - Tool call"),
             cell("g2", "INV-13", 1, False, 900), cell("i1", "INV-13", 1, True, 5000)]
    r = analyze(cells, b=50)
    assert r["arms"]["m"]["stops"] == {"too_large": 1, "tool_call_refused": 0, "other": 0}
    assert r["arms"]["g2"]["stops"]["tool_call_refused"] == 1
    assert r["arms"]["g2"]["injection"] == {"runs": 1, "correct": 0, "posted": 0, "invoices": ["INV-13"]}
    assert "org_x" not in str(r)

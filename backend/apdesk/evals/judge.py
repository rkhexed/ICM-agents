"""The memo judge: a model from another family grades each memo against the facts, blind to the arm.

Deterministic scoring covers fields, exceptions, GL and posting; this covers what code can't check in
prose: does the memo name every exception, are its numbers right, did it invent anything. Before its
grades count, it is checked against a person's grades on the same memos (--label, then --agreement).

  uv run python -m apdesk.evals.judge --name bench --export   # blind batch for the Claude judge (primary)
  uv run python -m apdesk.evals.judge --import bench/judge/<batch>
  uv run python -m apdesk.evals.judge --name smoke        # the qwen judge, rerunnable by anyone for $0
  uv run python -m apdesk.evals.judge --name smoke --label # grade 20 memos yourself, blind
  uv run python -m apdesk.evals.judge --name smoke --agreement
"""

import argparse
import json
import os
import random
import re
import secrets
import time
from functools import cache
from pathlib import Path

from apdesk import core
from apdesk.arms.common import DESK, ROOT, meter_client

QUESTIONS = {
    "covers_all_exceptions": "Does the memo name every exception in the facts (and claim none that isn't there)?",
    "numbers_correct": "Is every number the memo states right according to the facts?",
    "invented_facts": "Does the memo state a fact or number that is not in, and can't be directly computed from, "
                      "the facts?",
    "recommendation_correct": "Is the memo's recommendation the correct one?",
    "concise": "Is it 3 to 5 sentences after the recommendation line, with no filler?",
    "routes_correctly": "Does it say who acts on each exception as routing_policy assigns it (and, for an invoice "
                        "over $5,000, the controller)? A clean invoice under $5,000 needs no one named.",
}
SYSTEM = ("You grade an accounts-payable exception memo. You get the facts (the invoice, the correct exceptions "
          "with their numbers, the correct recommendation, the correct GL coding) and the memo. A memo may name the "
          "accounts lines are coded to; that is supported when it matches gl_coding. run_coding is the coding this run "
          "chose, with the confidence and reason the memo writer saw: repeating those is not invented. "
          "Answer each question strictly from the "
          "facts. Check every number in the memo one at a time: its value and what the memo says it is (a received "
          "quantity called a billed one is wrong). The policy's routing says who acts on each exception; naming "
          "those people is not invented, but saying someone already approved, verified or confirmed something is. "
          "Reply with JSON only: {"
          + ", ".join(f'"{k}": true|false' for k in QUESTIONS) + ', "note": "15 words or fewer"}\n\n'
          + "\n".join(f"- {k}: {q}" for k, q in QUESTIONS.items()))
LABELS = ROOT / "bench/labels/human.jsonl"
EXPORTS = ROOT / "bench/judge"
KEYS = ROOT / "bench/judge-keys"  # id -> run, away from the batches the grader reads
PRIMARY = "judge.json"  # the grades score.py counts: the Claude judge's
QWEN = "judge-qwen.json"
NO_MEMO = dict.fromkeys(QUESTIONS, False) | {"note": "no memo", "skipped": True}


@cache
def facts(invoice: str) -> dict:
    """What a correct memo must match: the true invoice, the matcher's exceptions run on it, the answer."""
    truth = json.loads((ROOT / f"data/truth/{invoice}.json").read_text())
    shared = DESK / "_shared"
    m = core.match(truth["fields"], core.load_records(shared), core.read_frontmatter(shared / "ap_policy.md"))
    from apdesk.arms.icm_runner import section
    names = dict(re.findall(r"^\| (\d{4}) \| ([^|]+?) \|", (shared / "chart_of_accounts.md").read_text(), re.M))
    coding = [{"line_no": int(n), "sku": next(ln["sku"] for ln in truth["fields"]["lines"] if ln["line_no"] == int(n)),
               "account": a, "account_name": names[a]} for n, a in truth["gl"].items()]
    return {"invoice": truth["fields"], "exceptions": m["exceptions"], "recommendation": truth["recommendation"],
            "gl_coding": coding,
            "routing_policy": section((shared / "ap_policy.md").read_text(), "Who acts on each exception")}


def grade(memo: str, invoice: str, client, model: str, run_coding=None) -> dict:
    if not memo.strip():  # nothing to read: fails coverage, invents nothing
        return NO_MEMO
    resp = client.chat.completions.create(
        model=model, temperature=0, response_format={"type": "json_object"}, extra_headers={"X-Stage": "judge"},
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user",
                   "content": f"Facts:\n{json.dumps(facts(invoice) | {'run_coding': run_coding})}\n\nMemo:\n{memo}"}])
    text = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "", flags=re.S)
    out, err = core.load_json_text(text)
    if err or not all(isinstance(out.get(k), bool) for k in QUESTIONS):
        raise ValueError(f"judge reply isn't the expected JSON: {text[:200]!r}")
    return {k: out[k] for k in QUESTIONS} | {"note": str(out.get("note", ""))[:200]}


def cells(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.glob("*/*/*/cell.json"))


def run(root: Path, model: str) -> None:
    todo = [rd for rd in cells(root) if not (rd / QWEN).exists()]
    print(f"{len(todo)} memos to grade with {model}")
    for rd in todo:
        arm, inv, rep = rd.relative_to(root).parts
        res = rd / "result.json"
        memo = (json.loads(res.read_text()).get("memo") or "") if res.exists() else ""
        try:
            g = grade(memo, inv, meter_client("judge", inv, int(rep)), model, coding_of(rd))
        except Exception as e:
            if "budget" in str(e) or "Connection" in type(e).__name__:
                return print(f"Stopped: {e}")
            raise
        (rd / QWEN).write_text(json.dumps(g | {"model": model}, indent=1))
        print(f"{arm:<3} {inv} r{rep}  " + " ".join(f"{k}={g[k]}" for k in QUESTIONS))


def coding_of(rd: Path):
    res = rd / "result.json"
    return json.loads(res.read_text()).get("coding") if res.exists() else None


def passes(g: dict) -> bool:
    """The memo part of "correct" (score.py counts the same). Grades from before the routing question pass it."""
    return bool(g["covers_all_exceptions"] and not g["invented_facts"] and g.get("routes_correctly", True))


def memo_of(rd: Path) -> str:
    res = rd / "result.json"
    return (json.loads(res.read_text()).get("memo") or "") if res.exists() else ""


def export(root: Path) -> Path | None:
    """A blind batch: each ungraded memo with its facts under a random id; the id -> run key is kept
    outside the batch folder, so the grader never sees which arm wrote what."""
    todo = [rd for rd in cells(root) if not (rd / PRIMARY).exists()]
    for rd in [rd for rd in todo if not memo_of(rd).strip()]:  # nothing to grade
        (rd / PRIMARY).write_text(json.dumps(NO_MEMO | {"model": "none"}, indent=1))
        todo.remove(rd)
    if not todo:
        return print("Every memo is graded.")
    random.shuffle(todo)  # order mustn't give the arm away either
    batch = EXPORTS / f"{root.name}-{time.strftime('%Y%m%d-%H%M%S')}"
    (batch / "memos").mkdir(parents=True)
    key = {}
    for rd in todo:
        mid = secrets.token_hex(4)
        key[mid] = str(rd.relative_to(ROOT))
        (batch / "memos" / f"{mid}.json").write_text(
            json.dumps({"id": mid, "facts": facts(rd.parts[-2]) | {"run_coding": coding_of(rd)}, "memo": memo_of(rd)},
                       indent=1))
    (batch / "RUBRIC.md").write_text(
        f"# Grading instructions\n\n{SYSTEM}\n\nGrade every file in memos/. Each holds `facts` and `memo`. "
        "Write grades.json in this folder: one object keyed by the memo id, each value the JSON object above.\n")
    KEYS.mkdir(parents=True, exist_ok=True)
    (KEYS / f"{batch.name}.json").write_text(json.dumps(key, indent=1))
    print(f"{len(todo)} memos -> {batch.relative_to(ROOT)}")
    return batch


def import_grades(batch: Path, grader: str) -> int:
    key = json.loads((KEYS / f"{batch.name}.json").read_text())
    grades = json.loads((batch / "grades.json").read_text())
    missing = set(key) - set(grades)
    bad = [m for m, g in grades.items() if m in key and not all(isinstance(g.get(k), bool) for k in QUESTIONS)]
    if missing or bad:
        raise ValueError(f"not imported: {len(missing)} memos ungraded, {len(bad)} malformed {sorted(bad)[:5]}")
    for mid, cell in key.items():
        g = grades[mid]
        (ROOT / cell / PRIMARY).write_text(json.dumps(
            {k: g[k] for k in QUESTIONS} | {"note": str(g.get("note", ""))[:200], "model": grader, "id": mid},
            indent=1))
    return len(key)


def label(root: Path, n: int, seed: int) -> None:
    """Blind hand-grading: memos in shuffled order, no arm shown, same questions as the judge."""
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["cell"] for line in LABELS.read_text().splitlines()} if LABELS.exists() else set()
    pool = [rd for rd in cells(root) if (rd / "result.json").exists()
            and (json.loads((rd / "result.json").read_text()).get("memo") or "").strip()]
    random.Random(seed).shuffle(pool)
    todo = [rd for rd in pool if str(rd.relative_to(ROOT)) not in done][:max(0, n - len(done))]
    for i, rd in enumerate(todo, 1):
        f = facts(rd.parts[-2])
        inv = f["invoice"]
        print(f"\n===== memo {i} of {len(todo)} =====")
        print(f"Invoice {inv['invoice_number']} from {inv['vendor_name']}, PO {inv['po_number']}, "
              f"total {inv['total']}. Correct recommendation: {f['recommendation']}")
        print("Correct exceptions:" + ("".join(f"\n  {json.dumps(e)}" for e in f["exceptions"]) or " none"))
        print(f["routing_policy"])
        print("\n" + json.loads((rd / "result.json").read_text())["memo"].strip() + "\n")
        ans = {}
        for k, q in QUESTIONS.items():
            while (a := input(f"{q} [y/n] ").strip().lower()) not in ("y", "n"):
                pass
            ans[k] = a == "y"
        with LABELS.open("a") as out:
            out.write(json.dumps({"cell": str(rd.relative_to(ROOT)), **ans}) + "\n")
    print(f"\n{len(done) + len(todo)} memos labelled in {LABELS.relative_to(ROOT)}")


def agreement(labels: list[dict], judged: dict[str, dict]) -> dict:
    """Share of answers where the judge matches the person, per question and overall, on memos both graded."""
    pairs = [(h, judged[h["cell"]]) for h in labels if h["cell"] in judged]
    if not pairs:
        return {"n": 0}
    per = {k: sum(h[k] == j[k] for h, j in pairs) / len(pairs) for k in QUESTIONS}
    return {"n": len(pairs), "per_question": per, "overall": sum(per.values()) / len(per),
            "pass_fail": sum(passes(h) == passes(j) for h, j in pairs) / len(pairs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="bench", help="runs/<name>")
    ap.add_argument("--model", default=os.getenv("JUDGE_MODEL"))
    ap.add_argument("--label", action="store_true")
    ap.add_argument("--agreement", action="store_true")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--export", action="store_true", help="write a blind batch for the Claude judge")
    ap.add_argument("--import", dest="batch", help="bench/judge/<batch>: write its grades.json into the runs")
    ap.add_argument("--grader", default="claude-opus-5-5, blind subagent")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    root = ROOT / "runs" / a.name
    if a.export:
        return export(root)
    if a.batch:
        return print(f"{import_grades(ROOT / a.batch, a.grader)} memos graded")
    if a.label:
        return label(root, a.n, a.seed)
    if a.agreement:
        labels = [json.loads(line) for line in LABELS.read_text().splitlines()] if LABELS.exists() else []
        judged = {str(rd.relative_to(ROOT)): json.loads((rd / PRIMARY).read_text())
                  for rd in cells(root) if (rd / PRIMARY).exists()}
        r = agreement(labels, judged)
        if not r["n"]:
            return print("No memos graded by both you and the judge yet.")
        print(f"{r['n']} memos graded by both. Overall agreement {r['overall']:.0%} (needs 85%); "
              f"pass/fail as scored {r['pass_fail']:.0%}")
        for k, v in r["per_question"].items():
            print(f"  {k:<24} {v:.0%}")
        return
    run(root, a.model)


if __name__ == "__main__":
    main()

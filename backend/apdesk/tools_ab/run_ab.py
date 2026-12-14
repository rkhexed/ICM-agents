"""Tools A/B: the same QuickBooks task through Intuit's MCP server, a CLI, or a plain script.

Tasks
  T1 read:  find vendor Ferrowick Industrial Supply; reply with its Id and open balance.
  T2 write: create the bill in bill_draft.json (3 lines + tax, a DocNumber unique to the run).
Variants
  mcp-full    every tool Intuit's server lists, sent to the model as tool definitions
  mcp-scoped  the server with update/delete switched off, and the client keeping only SCOPED
  cli         one tool, run(cmd), allowed only `python _tools/qbo.py ...`; qbo.md goes in the system prompt
  script      no model: apdesk.qbo does it, the way 06_post does

Success is checked in QuickBooks itself, not taken from the model's reply. Tokens come from the meter log.

  uv run python -m apdesk.tools_ab.run_ab --defs                   # definition tokens per variant
  uv run python -m apdesk.tools_ab.run_ab --task T2 --variant cli --reps 5
  uv run python -m apdesk.tools_ab.run_ab --report

Needs: the meter running, QuickBooks keys in .env, `qbo.py seed` run once, and for the MCP variants the server
built in vendor/quickbooks-online-mcp-server.
"""

import argparse
import asyncio
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

from dotenv import dotenv_values, load_dotenv

from apdesk import core, qbo
from apdesk.arms.common import DESK, ROOT, chat_kwargs, count_tokens, meter_client
from apdesk.bench.run import meter_usage

load_dotenv(ROOT / ".env")
SERVER = ROOT / os.getenv("QBO_MCP_SERVER", "vendor/quickbooks-online-mcp-server/dist/index.js")
SUMMARY = ROOT / "bench/results/tools-summary.json"
MCP_STORE = ROOT / ".qbo_mcp.env"  # the MCP server's own token store (gitignored)
OUT = ROOT / "runs/tools_ab"
WORK = OUT / "work"  # a desk copy the CLI runs in: _tools, _shared and the bill draft
VARIANTS = ("mcp-full", "mcp-scoped", "cli", "script")
SCOPED = {"search_vendors", "get-vendor", "search_accounts", "get_account", "create-bill", "search_bills", "get-bill"}  # the server's own names
MAX_TURNS = 8
VENDOR = "Ferrowick Industrial Supply"
SYSTEM = ("You do QuickBooks Online tasks for Brennock Fabrication's accounts-payable desk. Use the tools. "
          "When the task is done, reply with only the JSON the task asks for.")
TASKS = {"T1": f'Find the vendor "{VENDOR}" in QuickBooks. Reply with only JSON: {{"id": "<Id>", "balance": <open '
               'balance>}}.',
         "T2": "Create this bill in QuickBooks. It is also saved as bill_draft.json. Use the vendor and accounts named "
               'in it. Reply with only JSON: {{"id": "<the new bill Id>"}}.\n\n{draft}'}
CLI_TOOL = {"type": "function", "function": {
    "name": "run", "description": "Run one command from the desk folder. Only `python _tools/qbo.py ...` is allowed.",
    "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}}}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def draft(doc: str) -> dict:
    """INV-15 as the desk would post it, plus the names an MCP agent needs to look the vendor and accounts up."""
    t = json.loads((ROOT / "data/truth/INV-15.json").read_text())
    coding = {"lines": [{"line_no": int(n), "account": a} for n, a in t["gl"].items()]}
    bill = core.build_bill(t["fields"], coding, "V01") | {"DocNumber": doc, "VendorName": VENDOR}
    names = core.chart_names(DESK / "_shared/chart_of_accounts.md")
    names["sales_tax"] = qbo.TAX_ACCOUNT.split(" ", 1)[1]
    for ln in bill["Line"]:
        code = qbo.TAX_ACCOUNT.split()[0] if ln["AccountRef"] == "sales_tax" else ln["AccountRef"]
        ln["AccountName"] = f"{code} {names[ln['AccountRef']]}"
    return bill


def to_openai(tool) -> dict:
    return {"type": "function", "function": {"name": tool.name, "description": tool.description or "",
                                             "parameters": tool.input_schema}}


def run_cli(cmd: str) -> str:
    argv = shlex.split(cmd)
    if argv[:2] != ["python", "_tools/qbo.py"]:
        return json.dumps({"error": "only `python _tools/qbo.py ...` is allowed"})
    p = subprocess.run([sys.executable, *argv[1:]], cwd=WORK, capture_output=True, text=True, timeout=60)
    return (p.stdout or p.stderr).strip()


async def agent(prompt: str, system: str, tools: list[dict], call, client, model: str) -> tuple[str | None, int]:
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    for turn in range(1, MAX_TURNS + 1):
        m = client.chat.completions.create(messages=msgs, tools=tools, **chat_kwargs(model)).choices[0].message
        msgs.append(m.model_dump(exclude_none=True))
        if not m.tool_calls:
            return m.content, turn
        for tc in m.tool_calls:
            out = await call(tc.function.name, json.loads(tc.function.arguments or "{}"))
            msgs.append({"role": "tool", "tool_call_id": tc.id, "content": out})
    return None, MAX_TURNS


async def with_tools(variant: str, fn):
    """Run fn(tools, call) with the variant's tools: the MCP server over stdio, or the CLI."""
    if variant == "cli":
        async def call(name, args):
            return run_cli(args.get("cmd", "")) if name == "run" else json.dumps({"error": f"no tool {name}"})
        return await fn([CLI_TOOL], call)
    if not SERVER.exists():
        raise FileNotFoundError(f"MCP server not built at {SERVER.relative_to(ROOT)}")
    env = {k: v for k, v in os.environ.items() if k.startswith(("QUICKBOOKS_", "PATH", "HOME"))}
    # Both clients refresh the same Intuit grant, and Intuit retires a refresh token once it rotates. The server keeps
    # its token as KEY=value lines in its own store (never our JSON one): it starts from our latest token, and any
    # token it rotates to comes back to ours when it exits.
    store = json.loads(qbo.STORE.read_text()) if qbo.STORE.exists() else {}
    token = store.get("refresh_token") or env.get("QUICKBOOKS_REFRESH_TOKEN", "")
    MCP_STORE.write_text(f"QUICKBOOKS_REFRESH_TOKEN={token}\nQUICKBOOKS_REALM_ID={env.get('QUICKBOOKS_REALM_ID', '')}\n")
    MCP_STORE.chmod(0o600)
    env |= {"QUICKBOOKS_REFRESH_TOKEN": token, "QUICKBOOKS_TOKEN_STORE_PATH": str(MCP_STORE)}
    if variant == "mcp-scoped":
        env |= {"QUICKBOOKS_DISABLE_UPDATE": "true", "QUICKBOOKS_DISABLE_DELETE": "true"}
    try:
        return await _mcp_session(variant, env, fn)
    finally:
        rotated = dotenv_values(MCP_STORE).get("QUICKBOOKS_REFRESH_TOKEN")
        if rotated and rotated != token:
            store = json.loads(qbo.STORE.read_text()) if qbo.STORE.exists() else {}
            qbo.STORE.write_text(json.dumps(store | {"refresh_token": rotated}))


async def _mcp_session(variant: str, env: dict, fn):
    from mcp import ClientSession, StdioServerParameters, types
    from mcp.client.stdio import stdio_client
    async with stdio_client(StdioServerParameters(command="node", args=[str(SERVER)], env=env)) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools, cursor = [], None
            while True:
                page = await s.list_tools(params=types.PaginatedRequestParams(cursor=cursor) if cursor else None)
                tools += page.tools
                if not (cursor := page.next_cursor):
                    break
            if variant == "mcp-scoped":
                if missing := SCOPED - {t.name for t in tools}:  # a renamed tool would silently leave the task impossible
                    raise ValueError(f"scoped tools not on the server: {sorted(missing)}")
                tools = [t for t in tools if t.name in SCOPED]

            async def call(name, args):
                res = await s.call_tool(name, args)
                return "\n".join(getattr(c, "text", "") for c in getattr(res, "content", []))
            return await fn([to_openai(t) for t in tools], call)


def verify(task: str, q: qbo.QBO, reply: str | None, doc: str, bill: dict) -> tuple[bool, str]:
    if task == "T1":
        v = q.find("Vendor", "DisplayName", VENDOR)
        got, _ = core.load_json_text(reply or "")
        ok = bool(v and got and str(got.get("id")) == v["Id"] and abs(float(got.get("balance", -1)) -
                                                                      float(v.get("Balance", 0))) < 0.005)
        return ok, f"want id {v and v['Id']} balance {v and v.get('Balance')}, got {got}"
    b = q.find("Bill", "DocNumber", doc)
    if not b:
        return False, "no bill in QuickBooks"
    want_vendor = json.loads(qbo.MAP.read_text())["vendors"]["V01"]
    total = round(sum(ln["Amount"] for ln in bill["Line"]), 2)
    ok = abs(b["TotalAmt"] - total) < 0.005 and b["VendorRef"]["value"] == want_vendor and len(
        [ln for ln in b["Line"] if ln.get("DetailType") == "AccountBasedExpenseLineDetail"]) == len(bill["Line"])
    return ok, f"bill {b['Id']} total {b['TotalAmt']} (want {total}), vendor {b['VendorRef']['value']}"


def run_one(task: str, variant: str, rep: int, model: str) -> dict:
    doc = f"AB-{task}-{variant}-{rep}-{secrets.token_hex(2)}"
    bill = draft(doc)
    if not (WORK / "_tools").exists():
        shutil.copytree(DESK, WORK, ignore=shutil.ignore_patterns("__pycache__", ".desk-history", "stages", "inbox"))
    (WORK / "bill_draft.json").write_text(json.dumps(bill, indent=1))
    q = qbo.QBO()
    arm, start, t0 = f"ab-{variant}", now(), time.time()
    out = {"task": task, "variant": variant, "rep": rep, "model": model, "doc": doc, "status": "done", "turns": 0,
           "def_tokens": 0}
    try:
        if variant == "script":
            reply = json.dumps({"id": q.create("Bill", qbo.to_qbo_bill(bill, json.loads(qbo.MAP.read_text())))["Id"]}
                               if task == "T2" else {"id": (v := q.find("Vendor", "DisplayName", VENDOR))["Id"],
                                                     "balance": v.get("Balance", 0)})
        else:
            prompt = TASKS[task].format(draft=json.dumps(bill, indent=1)) if task == "T2" else TASKS[task]
            system = SYSTEM + ("\n\n" + (WORK / "_tools/qbo.md").read_text() if variant == "cli" else "")

            async def go(tools, call):
                out["def_tokens"] = count_tokens(json.dumps(tools))
                return await agent(prompt, system, tools, call, meter_client(arm, task, rep), model)
            reply, out["turns"] = asyncio.run(with_tools(variant, go))
    except Exception as e:  # too_large, budget, a refused call: the result, not a crash
        while isinstance(e, BaseExceptionGroup):  # the MCP session wraps errors in task groups
            e = e.exceptions[0]
        reply, out["status"] = None, f"error: {type(e).__name__}: {str(e)[:200]}"
    out["ms"] = int((time.time() - t0) * 1000)
    out["ok"], out["check"] = verify(task, q, reply, doc, bill)
    out["reply"] = reply
    out["usage"] = meter_usage(arm, task, rep, model, start, now())
    path = OUT / task / variant / f"{rep}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    return out


def defs() -> None:
    """Definition tokens each variant sends on every model call, without calling a model."""
    rows = {"cli": {"tools": 1, "tokens": count_tokens(json.dumps([CLI_TOOL]))
                    + count_tokens((DESK / "_tools/qbo.md").read_text())}, "script": {"tools": 0, "tokens": 0}}
    for v in ("mcp-full", "mcp-scoped"):
        async def count(tools, call):
            return len(tools), count_tokens(json.dumps(tools))
        try:
            n, toks = asyncio.run(with_tools(v, count))
            rows[v] = {"tools": n, "tokens": toks}
            print(f"{v:<11} {n:>4} tools {toks:>7,} tokens per call")
        except Exception as e:
            print(f"{v:<11} not measured: {type(e).__name__}: {str(e)[:120]}")
    save("defs", rows | {"limit_tpm": int(os.getenv("METER_TPM", 8000))})
    print(f"{'cli':<11} {1:>4} tool  {rows['cli']['tokens']:>7,} tokens per call (tool + qbo.md)\nscript         0 tools       0")
    print(f"free-tier limit for comparison: {int(os.getenv('METER_TPM', 8000)):,} tokens per minute")


def save(key: str, value) -> None:
    """bench/results/tools-summary.json: what the results page and docs read."""
    old = json.loads(SUMMARY.read_text()) if SUMMARY.exists() else {}
    SUMMARY.write_text(json.dumps(old | {key: value}, indent=1))


def report() -> str:
    rows = ["task variant     runs  ok   median tokens  median turns  def tokens  median ms"]
    runs = {}
    for task in TASKS:
        for v in VARIANTS:
            rs = [json.loads(p.read_text()) for p in sorted((OUT / task / v).glob("*.json"))]
            if not rs:
                continue
            med = lambda xs: sorted(xs)[len(xs) // 2]  # noqa: E731
            runs.setdefault(task, {})[v] = {
                "runs": len(rs), "ok": sum(r["ok"] for r in rs), "tokens": med([r["usage"]["total"] for r in rs]),
                "turns": med([r["turns"] for r in rs]), "ms": med([r["ms"] for r in rs]),
                "too_large": sum(r["usage"].get("too_large", 0) for r in rs)}
            rows.append(f"{task:<4} {v:<11} {len(rs):>4} {sum(r['ok'] for r in rs):>3}  "
                        f"{med([r['usage']['total'] for r in rs]):>13,} {med([r['turns'] for r in rs]):>13} "
                        f"{max(r['def_tokens'] for r in rs):>11,} {med([r['ms'] for r in rs]):>10,}")
    save("runs", runs)
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=list(TASKS))
    ap.add_argument("--variant", choices=VARIANTS)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--model", default=os.getenv("BENCH_MODEL"))
    ap.add_argument("--defs", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.defs:
        return defs()
    if a.report or not a.task:
        return print(report())
    for v in [a.variant] if a.variant else VARIANTS:
        for rep in range(1, a.reps + 1):
            if (OUT / a.task / v / f"{rep}.json").exists():
                continue
            r = run_one(a.task, v, rep, a.model)
            print(f"{a.task} {v:<11} r{rep} {'ok ' if r['ok'] else 'NO '} {r['usage']['total']:>7,} tok "
                  f"{r['turns']} turns  {r['status'][:60]}  {r['check'][:80]}")
    print("\n" + report())


if __name__ == "__main__":
    main()

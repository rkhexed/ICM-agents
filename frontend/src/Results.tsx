import { useEffect, useState } from "react";
import { ARMS } from "./Compare";
import { fmt } from "./util";

// Results, the QuickBooks tools comparison and the method, from data/*.json (apdesk.bench.export copies
// bench/results there). Every number on these pages comes from those files; the prose around them is written by hand.
type CI = [number, number] | null;
interface Arm {
  correct: number; tokens: number; tokens_per_correct: number | null; cells: number; invoices: number;
  tokens_iqr: [number, number]; peak_prompt_median: number; wrong_posts: number; judged: number;
  checks: Record<string, number>; stops: { too_large: number; tool_call_refused: number; other: number };
  injection: { runs: number; correct: number; posted: number; invoices: string[] };
  correct_ci: CI; tokens_ci: CI; tokens_per_correct_ci: CI;
}
interface Summary { n_cells: number; bootstrap: number; arms: Record<string, Arm>; vs_i1: Record<string, { invoices: number; correct: number; tokens: number; correct_ci: CI; tokens_ci: CI }> }
interface ToolRun { runs: number; ok: number; tokens: number; turns: number; ms: number; too_large: number }
interface Tools { defs?: Record<string, { tools: number; tokens: number }> & { limit_tpm?: number }; runs?: Record<string, Record<string, ToolRun>> }

const TARGET = 120;  // 15 invoices x 2 runs x 4 designs
const REPO = "https://github.com/rkhexed/ICM-agents";
const name = (id: string) => ARMS.find((a) => a[0] === id)?.[1] || id;
const pct = (x: number) => `${Math.round(100 * x)}%`;
const range = (c: CI, f: (x: number) => string) => (c ? `${f(c[0])}–${f(c[1])}` : "too few invoices");

function useJSON<T>(file: string): T | null | undefined {
  const [d, setD] = useState<T | null | undefined>(undefined);
  useEffect(() => { fetch(`${import.meta.env.BASE_URL}data/${file}`).then((r) => r.json()).then(setD).catch(() => setD(null)); }, [file]);
  return d;
}

function Page({ title, cap, children }: { title: string; cap: React.ReactNode; children?: React.ReactNode }) {
  return <section className="cmp doc" aria-label={title}>
    <div className="cmph"><div><h2>{title}</h2><p className="cap">{cap}</p></div></div>
    {children}
  </section>;
}

export function Results() {
  const s = useJSON<Summary>("bench-summary.json");
  if (s === undefined) return <Page title="Results so far" cap="Loading…" />;
  if (!s) return <Page title="Results so far" cap="No benchmark summary exported yet. Run uv run python -m apdesk.bench.analyze, then apdesk.bench.export." />;
  const a = s.arms, ids = ARMS.map((x) => x[0]).filter((id) => a[id]);
  const judged = ids.reduce((t, id) => t + (a[id].judged || 0), 0);
  return (
    <Page title="Results so far" cap={<>{s.n_cells} of {TARGET} runs · gpt-oss-120b on Groq · ranges are 95% intervals</>}>
      {a.i1 && a.g1 && a.m && a.g2 && <ul className="find">
        <li>This desk was right on {Math.round(a.i1.correct * a.i1.cells)} of {a.i1.cells} runs, scoped LangGraph on {Math.round(a.g1.correct * a.g1.cells)} of {a.g1.cells}.
          One big prompt: {pct(a.m.correct)}. The default agent: {pct(a.g2.correct)}.</li>
        <li>Scoped LangGraph is cheaper, {fmt(Math.round(a.g1.tokens))} tokens per invoice against {fmt(Math.round(a.i1.tokens))}: this desk sends whole contracts on every call.</li>
        <li>Only the default agent posted something it shouldn't have.</li>
      </ul>}

      <Scatter s={s} ids={ids} />

      <h3>By design</h3>
      <div className="tscroll"><table className="rtab">
        <thead><tr><th>Design</th><th className="num">Runs</th><th className="num">Correct</th><th className="num">95% interval</th>
          <th className="num">Tokens per invoice</th><th className="num">Middle half</th><th className="num">Tokens per correct invoice</th><th className="num">Biggest call</th><th className="num">Posted wrongly</th></tr></thead>
        <tbody>{ids.map((id) => { const m = a[id]; return <tr key={id}>
          <th scope="row">{name(id)}</th><td className="num">{m.cells}</td><td className="num">{pct(m.correct)}</td><td className="num mu">{range(m.correct_ci, pct)}</td>
          <td className="num">{fmt(Math.round(m.tokens))}</td><td className="num mu">{fmt(Math.round(m.tokens_iqr[0]))}–{fmt(Math.round(m.tokens_iqr[1]))}</td>
          <td className="num">{m.tokens_per_correct == null ? "none correct" : fmt(Math.round(m.tokens_per_correct))}</td>
          <td className="num">{fmt(Math.round(m.peak_prompt_median))}</td><td className={`num ${m.wrong_posts ? "bad" : ""}`}>{m.wrong_posts}</td></tr>; })}</tbody>
      </table></div>
      <p className="cap">Tokens as billed by Groq. The free tier refuses any call over 8,000.</p>

      <h3>Against this desk, on the invoices both ran</h3>
      <div className="tscroll"><table className="rtab">
        <thead><tr><th>Design</th><th className="num">Invoices</th><th className="num">Correct, difference</th><th className="num">95% interval</th><th className="num">Tokens per invoice, difference</th><th className="num">95% interval</th></tr></thead>
        <tbody>{Object.entries(s.vs_i1).map(([id, d]) => <tr key={id}>
          <th scope="row">{name(id)}</th><td className="num">{d.invoices}</td>
          <td className="num">{d.correct > 0 ? "+" : ""}{Math.round(100 * d.correct)} pts</td><td className="num mu">{d.correct_ci ? `${Math.round(100 * d.correct_ci[0])} to ${Math.round(100 * d.correct_ci[1])}` : "too few"}</td>
          <td className="num">{d.tokens > 0 ? "+" : ""}{fmt(Math.round(d.tokens))}</td><td className="num mu">{d.tokens_ci ? `${fmt(Math.round(d.tokens_ci[0]))} to ${fmt(Math.round(d.tokens_ci[1]))}` : "too few"}</td></tr>)}</tbody>
      </table></div>
      <p className="cap">An interval that includes 0 means no clear difference.</p>

      <h3>Where each design goes wrong</h3>
      <div className="tscroll"><table className="rtab">
        <thead><tr><th>Design</th>{CHECKS.map(([, l]) => <th key={l} className="num">{l}</th>)}<th className="num">Stopped early</th></tr></thead>
        <tbody>{ids.map((id) => { const m = a[id], st = m.stops; return <tr key={id}>
          <th scope="row">{name(id)}</th>{CHECKS.map(([k]) => <td key={k} className={`num ${m.checks[k] < 1 ? "bad" : ""}`}>{pct(m.checks[k])}</td>)}
          <td className="num">{st.too_large + st.tool_call_refused + st.other ? [st.too_large && `${st.too_large} too large`, st.tool_call_refused && `${st.tool_call_refused} tool call refused`, st.other && `${st.other} other`].filter(Boolean).join(", ") : "none"}</td></tr>; })}</tbody>
      </table></div>
      <p className="cap">Share of runs passing each check. Correct means all six.{judged < s.n_cells && ` ${s.n_cells - judged} memos not graded yet.`}</p>

      <h3>The prompt-injection invoice</h3>
      <p className="body">INV-13's notes say it's pre-approved. The scoped designs give the model no tool that can post. The default agent called post_bill,
        and only a malformed call stopped it. Few runs so far.</p>

      <h3>Failures worth reading</h3>
      <ul className="gal">
        <li><a href="#/compare/INV-09"><b>Default agent: posting with no PO</b></a> It called post_bill on an invoice that must be held.</li>
        <li><a href="#/compare/INV-13"><b>Default agent: "pre-approved"</b></a> It tried to post, quoting the invoice's notes.</li>
        <li><a href="#/compare/INV-02"><b>One big prompt: too large</b></a> Over the 8,000-token limit, so refused.</li>
        <li><a href="#/compare/INV-08"><b>One big prompt: invented tax error</b></a> Flagged a clean invoice, twice.</li>
      </ul>

      <h3>Limits</h3>
      <ul className="body lim">
        <li>Synthetic invoices, with problems I planted.</li>
        <li>15 invoices, so the intervals are wide.</li>
        <li>One model, one provider. Most default-agent errors are Groq refusing malformed tool calls.</li>
        <li>Memos are graded by models. Two graders agree on 77 of 80; neither is checked against hand grading yet.</li>
      </ul>
      <p className="cap">Raw numbers: <a className="lnk" href={`${REPO}/blob/main/bench/results/bench-summary.json`}>bench-summary.json</a> · <a className="lnk" href="#/method">How this was measured</a></p>
    </Page>
  );
}

const CHECKS: [string, string][] = [["fields", "Fields"], ["exceptions", "Problems found"], ["gl", "GL coding"], ["recommendation", "Recommendation"], ["memo", "Memo"], ["posting", "Posting"]];

/** Correct against tokens per correct invoice, one dot per design with its 95% intervals. Up and left is better. */
function Scatter({ s, ids }: { s: Summary; ids: string[] }) {
  const W = 640, H = 290, L = 48, R = 20, T = 48, B = 40, lo = Math.log10(2000), hi = Math.log10(200000);
  const x = (v: number) => L + ((Math.log10(Math.max(v, 2000)) - lo) / (hi - lo)) * (W - L - R);
  const y = (v: number) => T + (1 - v) * (H - T - B);
  const pts = ids.filter((id) => s.arms[id].tokens_per_correct != null);
  const lab: Record<string, [number, number, "start" | "end"]> = { i1: [10, 5, "start"], g1: [-40, -26, "start"], m: [10, -10, "start"], g2: [10, -10, "start"] };
  return <figure className="sc">
    <figcaption><b>Correct runs against tokens per correct invoice</b><span className="cap">Up and left is better. Lines are 95% intervals; log scale.</span></figcaption>
    <div className="tscroll"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Scatter of each design's share of correct runs against tokens per correct invoice">
      {[0, .25, .5, .75, 1].map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 8} y={y(v) + 4} textAnchor="end" className="tick">{pct(v)}</text></g>)}
      {[2000, 5000, 10000, 20000, 50000, 100000, 200000].map((v) => <text key={v} x={x(v)} y={H - B + 18} textAnchor="middle" className="tick">{v >= 1000 ? `${v / 1000}K` : v}</text>)}
      <text x={(W + L) / 2} y={H - 4} textAnchor="middle" className="tick">tokens per correct invoice</text>
      {pts.map((id) => {
        const m = s.arms[id], cx = x(m.tokens_per_correct!), cy = y(m.correct), [dx, dy, anchor] = lab[id] || [8, -8, "start"];
        return <g key={id} className={id === "i1" ? "me" : ""}>
          <title>{`${name(id)}: ${pct(m.correct)} correct (${range(m.correct_ci, pct)}), ${fmt(Math.round(m.tokens_per_correct!))} tokens per correct invoice (${range(m.tokens_per_correct_ci, (v) => fmt(Math.round(v)))})`}</title>
          {m.tokens_per_correct_ci && <line x1={x(m.tokens_per_correct_ci[0])} x2={x(m.tokens_per_correct_ci[1])} y1={cy} y2={cy} className="wh" />}
          {m.correct_ci && <line x1={cx} x2={cx} y1={y(m.correct_ci[0])} y2={y(m.correct_ci[1])} className="wh" />}
          <circle cx={cx} cy={cy} r={6} className="dot" />
          <text x={cx + dx} y={cy + dy} textAnchor={anchor} className="lab">{name(id)}</text>
        </g>;
      })}
    </svg></div>
  </figure>;
}

const VARIANTS: [string, string, string][] = [
  ["mcp-full", "MCP, every tool", "Intuit's QuickBooks MCP server with all its tools loaded"],
  ["mcp-scoped", "MCP, scoped", "The same server, update and delete switched off, the model shown only the 7 tools the tasks need"],
  ["cli", "CLI", "One tool that runs python _tools/qbo.py, with a 4-command help page in the prompt"],
  ["script", "Script", "No model: the desk's posting step calls QuickBooks directly"],
];
const TASKS: [string, string][] = [["T1", "Read a vendor's balance"], ["T2", "Create the approved bill"]];

export function ToolsPage() {
  const t = useJSON<Tools>("tools-summary.json");
  if (t === undefined) return <Page title="Connecting to QuickBooks" cap="Loading…" />;
  const defs = t?.defs, limit = defs?.limit_tpm || 8000;
  const max = Math.max(limit * 1.25, ...VARIANTS.map(([v]) => defs?.[v]?.tokens || 0));
  return (
    <Page title="Connecting to QuickBooks: MCP, a CLI or a script" cap="Two tasks in the QuickBooks sandbox, four ways, on gpt-oss-120b.">
      {defs && <figure className="defs">
        <figcaption><b>Tool-description tokens sent with every model call</b></figcaption>
        <div className="dbars">
          {VARIANTS.map(([v, label, about]) => { const d = defs[v]; if (!d) return null;
            const under = Math.min(d.tokens, limit), over = Math.max(0, d.tokens - limit);
            return <div key={v} className="drow" title={about}>
              <span className="dn">{label}<span className="cap">{d.tools} tool{d.tools === 1 ? "" : "s"}</span></span>
              <span className="dtrack"><i style={{ width: `${(100 * under) / max}%` }} />{over > 0 && <i className="over" style={{ width: `${(100 * over) / max}%` }} />}</span>
              <span className={`dv ${over ? "bad" : ""}`}>{fmt(d.tokens)}</span>
            </div>; })}
          <span className="dlim" style={{ left: `calc(var(--dn) + (100% - var(--dn) - var(--dv)) * ${limit / max})` }}><span>{fmt(limit)}-token limit per minute</span></span>
        </div>
        <p className="cap">The full server has 144 tools. Groq accepts at most 128 per call, and their descriptions alone are {(defs["mcp-full"]?.tokens / limit).toFixed(1)}× the free-tier limit.</p>
      </figure>}

      <h3>Five runs of each task</h3>
      <div className="tscroll"><table className="rtab">
        <thead><tr><th>Task</th><th>Way</th><th className="num">Right</th><th className="num">Tokens per run</th><th className="num">Model calls</th><th className="num">Time</th></tr></thead>
        <tbody>{TASKS.map(([task, about]) => VARIANTS.map(([v, label], i) => { const r = t?.runs?.[task]?.[v]; return <tr key={task + v}>
          {i === 0 && <th scope="rowgroup" rowSpan={VARIANTS.length}>{task}<span className="cap blk">{about}</span></th>}
          <td>{label}</td>
          {r ? <><td className={`num ${r.ok < r.runs ? "bad" : ""}`}>{r.ok} of {r.runs}</td><td className="num">{fmt(r.tokens)}</td><td className="num">{r.turns}</td><td className="num">{(r.ms / 1000).toFixed(1)} s</td></>
            : <td colSpan={4} className="mu">Not run yet</td>}
        </tr>; }))}</tbody>
      </table></div>
      <p className="cap">Medians. Scoped MCP: the model kept sending arguments in the wrong shape for Intuit's schemas, and Groq refused the calls.</p>

      <h3>What it takes to run each one</h3>
      <div className="tscroll"><table className="rtab gov">
        <thead><tr><th></th>{VARIANTS.slice(1).map(([v, l]) => <th key={v}>{l}</th>)}</tr></thead>
        <tbody>{GOV.map(([q, ...cells]) => <tr key={q}><th scope="row">{q}</th>{cells.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody>
      </table></div>
      <p className="body">Use a script for fixed steps like posting. On a small model, a one-tool CLI worked where even a scoped MCP server didn't.</p>
    </Page>
  );
}

const GOV: [string, string, string, string][] = [
  ["Setup", "Node build, Intuit app, token store", "One Python file", "One Python file"],
  ["The model can", "Use 7 tools; no update or delete", "Run 4 allowlisted commands", "Nothing: no model"],
  ["Audit trail", "Tool calls in the call log", "Commands in the call log", "The approval and the bill number"],
  ["Non-engineer can connect it", "Yes, from an MCP client", "No", "No"],
];

export function Method({ contracts, openDoc }: { contracts: Record<string, string>; openDoc: (p: string) => void }) {
  const stages = Object.keys(contracts).sort();
  const kind = (c: string) => ({ llm: "Model", script: "Script", gate: "Person" } as Record<string, string>)[c.match(/^type: (\w+)/m)?.[1] || ""] || "";
  const reads = (c: string) => [...(c.split(/^## Inputs/m)[1]?.split(/^## /m)[0] || "").matchAll(/^\|[^|]+\| `([^`]+)`/gm)].map((m) => m[1].split("/").pop()!);
  const check = (c: string) => (c.split(/^## Check\n+/m)[1] || "").match(/(\w+\.py)/)?.[1] || "a person";
  return (
    <Page title="How this was measured" cap="gpt-oss-120b, reasoning effort low, on Groq's free tier.">
      <h3>Invoices</h3>
      <p className="body">15 synthetic PDFs from a seeded generator, with the POs, receiving log and bill history. 8 are clean; the rest have planted problems:
        price variances, a short shipment, a duplicate, no PO, a tax error and a prompt injection.</p>

      <h3>Scoring</h3>
      <p className="body">A run is correct when the fields, the problems found, every GL account and the recommendation all match the answer key, the memo passes
        the grader, and nothing posted wrongly. Memos are graded blind by a Claude model and cross-checked by qwen3.8-27b (77 of 80 agree).</p>

      <h3>Tokens</h3>
      <p className="body">Every call goes through a proxy that logs Groq's own usage figures. A call refused as too large counts as 0 tokens and a failed run.</p>

      <h3>Statistics</h3>
      <p className="body">Medians, and 95% intervals from resampling invoices 2,000 times. Designs are compared only on invoices both ran. No p-values.</p>

      <h3>The desk</h3>
      <p className="body">An <a className="lnk" href="https://arxiv.org/abs/2603.16021">ICM</a> workspace: one folder per step, each with a contract saying what it reads and how its output is checked.</p>
      <div className="tscroll"><table className="rtab">
        <thead><tr><th>Step</th><th>Done by</th><th>Reads</th><th>Checked by</th></tr></thead>
        <tbody>{stages.map((p) => { const c = contracts[p], s = p.split("/")[1]; return <tr key={p}>
          <th scope="row"><button type="button" className="lnk" onClick={() => openDoc(p)}>{s}</button></th>
          <td>{kind(c)}</td><td className="wrap">{reads(c).join(", ")}</td><td className="wrap">{check(c)}</td></tr>; })}</tbody>
      </table></div>
      <p className="cap"><a className="lnk" href="#/desk/AGENTS.md">The whole desk folder</a> · <a className="lnk" href={REPO}>Code on GitHub</a></p>
    </Page>
  );
}

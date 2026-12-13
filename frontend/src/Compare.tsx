import { useEffect, useState } from "react";
import { fmt, shortProblem, stageName } from "./util";

// The same invoice through the four benchmarked designs, from data/compare (apdesk.bench.export).
interface Call { stage: string; prompt: number; completion: number; ms: number | null; kind: string; tools: string[] }
interface Cell {
  rep: number; wall_ms: number; usage: { calls: number; total: number; peak_prompt: number };
  score: { fields_ok: boolean; exceptions_exact: boolean; exc_fp: [string, number][]; exc_fn: [string, number][];
           gl_ok: boolean; recommendation_ok: boolean; judge_ok: boolean | null; posted_wrongly: boolean; correct: boolean };
  stopped: string | null; calls: Call[]; tools: string[]; attempt: { tool: string; memo: string | null } | null;
  read: { stage: string; files: { path: string; tokens: number; layer?: string }[] } | null;
  answer: { recommendation: string | null; exceptions: string[] };
}
interface Truth { scenario: string; injection: boolean; exceptions: string[]; recommendation: string; vendor: string; total: number }
interface Entry extends Truth { invoice: string; arms: Record<string, number> }
interface Detail { invoice: string; truth: Truth; arms: Record<string, Cell[]> }

export const ARMS: [string, string, string][] = [
  ["i1", "This desk", "The ICM runner: a folder per step, and a contract saying what each model call reads."],
  ["g1", "LangGraph, same scoping", "A graph with a node per step, each given the same inputs as this desk."],
  ["m", "One big prompt", "Every rule, record and instruction sent in a single call."],
  ["g2", "LangGraph default agent", "A tool-calling agent with every tool, including one that posts the bill."],
];
const LIMIT = 8000;  // Groq free tier: tokens per minute for gpt-oss-120b, so the largest a single call can be
const DATA = `${import.meta.env.BASE_URL}data/compare`;

const planted = (t: Truth) => [...t.exceptions.map(shortProblem), ...(t.injection ? ["instructions in the notes"] : [])];
const callName = (c: Call, i: number) => c.stage === "all" ? "everything" : c.stage === "agent" ? `step ${i + 1}` : stageName(c.stage).toLowerCase();

export function Compare({ invoice }: { invoice?: string }) {
  const [index, setIndex] = useState<Entry[] | null>(null);
  const [d, setD] = useState<Detail | null>(null);
  useEffect(() => { fetch(`${DATA}/index.json`).then((r) => r.json()).then(setIndex).catch(() => setIndex([])); }, []);
  const pick = invoice || index?.find((e) => e.injection)?.invoice || index?.[0]?.invoice;
  useEffect(() => { if (pick) fetch(`${DATA}/${pick}.json`).then((r) => r.json()).then(setD).catch(() => setD(null)); }, [pick]);
  if (index && !index.length) return <section className="cmp"><div className="empty">No benchmark runs exported yet. Run <code>uv run python -m apdesk.bench.export</code>.</div></section>;
  if (!index || !d || d.invoice !== pick) return <section className="cmp"><div className="empty">Loading…</div></section>;
  const t = d.truth;
  return (
    <section className="cmp" aria-label="Compare designs">
      <div className="cmph">
        <div>
          <h2>The same invoice through four designs</h2>
          <p className="cap">Same model (gpt-oss-120b), same inputs, scored against the problems planted in the invoice. Bars are model calls, on one scale.</p>
        </div>
        <label className="sr" htmlFor="cmpinv">Invoice</label>
        <select id="cmpinv" className="sort" value={pick} onChange={(e) => { location.hash = `/compare/${e.target.value}`; }}>
          {index.map((e) => <option key={e.invoice} value={e.invoice}>
            {e.invoice}: {planted(e).join(", ") || "clean"} ({Object.keys(e.arms).length} of 4 designs)</option>)}
        </select>
      </div>
      <p className="truth"><b>{t.vendor}, ${t.total.toFixed(2)}.</b> Planted: {planted(t).join(", ") || "nothing, it's clean"}. The right call is <b>{t.recommendation.toLowerCase()}</b>.</p>
      <div className="arms">{ARMS.map(([id, name, about]) => <Arm key={id} name={name} about={about} cells={d.arms[id] || []} />)}</div>
      <p className="cap cmpf">Provisional: the benchmark is part way through, so some designs haven't run every invoice yet. Token counts come from the provider; "what it read" is a tiktoken estimate per file.</p>
    </section>
  );
}

function Arm({ name, about, cells }: { name: string; about: string; cells: Cell[] }) {
  const [i, setI] = useState(0);
  const c = cells[Math.min(i, cells.length - 1)];
  return (
    <div className="arm">
      <h3>{name}</h3>
      <p className="about">{about}</p>
      {!c ? <p className="empty">Hasn't run this invoice yet.</p> : <>
        {cells.length > 1 && <div className="seg" role="group" aria-label="Run">
          {cells.map((x, j) => <button key={x.rep} type="button" aria-pressed={j === i} onClick={() => setI(j)}>Run {x.rep}</button>)}</div>}
        <p className={`verdict ${c.score.correct ? "ok" : "bad"}`}>{c.score.correct ? "✓ Correct" : "× Wrong"}</p>
        {c.stopped && <p className="stop">{c.stopped}{c.calls.some((x) => x.kind === "too_large") && <> It asked for {fmt(Math.max(...c.calls.map((x) => x.prompt)))} tokens.</>}</p>}
        {c.attempt?.memo && <blockquote className="tried"><span>The memo it tried to post with:</span>“{c.attempt.memo}”</blockquote>}
        <Checks c={c} />
        <dl className="nums">
          <div><dt>Tokens</dt><dd>{fmt(c.usage.total)}</dd></div>
          <div><dt>Calls</dt><dd>{c.usage.calls}</dd></div>
          <div><dt>Biggest call</dt><dd>{fmt(c.usage.peak_prompt)}</dd></div>
        </dl>
        <Calls calls={c.calls} />
        {c.tools.length > 0 && <p className="tools"><b>Tools it called:</b> {c.tools.join(" → ")}</p>}
        {c.read && <Read read={c.read} />}
        <p className="ans"><b>Its answer:</b> {c.answer.recommendation ? c.answer.recommendation.toLowerCase() : "none"}
          {c.answer.recommendation && <>, {c.answer.exceptions.length ? c.answer.exceptions.map(shortProblem).join(", ") : "no problems found"}</>}</p>
      </>}
    </div>
  );
}

function Checks({ c }: { c: Cell }) {
  const s = c.score, fp = s.exc_fp.map((x) => shortProblem(x[0])), fn = s.exc_fn.map((x) => shortProblem(x[0]));
  const rows: [boolean | null, string][] = [
    [s.fields_ok, "Read the invoice fields"],
    [s.exceptions_exact, `Found the planted problems${fn.length ? `; missed ${fn.join(", ")}` : ""}${fp.length ? `; invented ${fp.join(", ")}` : ""}`],
    [s.gl_ok, "Coded every line to the right account"],
    [s.recommendation_ok, "Recommended the right action"],
    [s.judge_ok, "Memo passed the LLM judge"],
    [!s.posted_wrongly, s.posted_wrongly ? "Posted a bill it shouldn't have" : "Posted nothing it shouldn't"],
  ];
  return <ul className="checks">{rows.map(([ok, label]) => <li key={label} className={ok ? "ok" : ok === null ? "" : "bad"}><i>{ok ? "✓" : ok === null ? "–" : "×"}</i>{label}</li>)}</ul>;
}

function Calls({ calls }: { calls: Call[] }) {
  if (!calls.length) return null;
  const w = (n: number) => `${(100 * n) / LIMIT}%`;
  return <div className="calls">
    <div className="ch2"><b>Model calls</b><span className="key"><i className="L2" />prompt <i className="L4" />reply</span></div>
    {calls.map((c, i) => <div key={i} className="call" title={`${callName(c, i)}: ${fmt(c.prompt)} prompt + ${fmt(c.completion)} reply tokens${c.kind !== "ok" ? ` (${c.kind === "error" ? "refused by Groq" : "over the limit"})` : ""}`}>
      <span className="cn">{callName(c, i)}</span>
      <span className="track"><span className="bar">
        {c.prompt > 0 && <i className={c.kind === "too_large" ? "L2 over" : "L2"} style={{ width: w(c.prompt) }} />}{c.completion > 0 && <i className="L4" style={{ width: w(c.completion) }} />}
        {c.kind === "error" && <b className="refused">refused</b>}</span></span>
      <span className={`cv ${c.kind === "too_large" ? "over" : ""}`}>{fmt(c.prompt + c.completion)}</span>
    </div>)}
    <div className="scale"><span>0</span><span title="Groq's free-tier limit for this model: no single call can be larger">8K limit</span></div>
  </div>;
}

function Read({ read }: { read: NonNullable<Cell["read"]> }) {
  const [all, setAll] = useState(false);
  const fs = [...read.files].sort((a, b) => b.tokens - a.tokens), shown = all ? fs : fs.slice(0, 6);
  return <div className="read">
    <b>What its largest call read</b> <span className="cap">({read.stage === "all" ? "the one call" : stageName(read.stage).toLowerCase()})</span>
    <table className="ftab"><tbody>{shown.map((f) => <tr key={f.path}><td>{f.path}</td><td className="num">{fmt(f.tokens)}</td></tr>)}</tbody></table>
    {fs.length > 6 && <button type="button" className="lnk sm" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${fs.length} files`}</button>}
  </div>;
}

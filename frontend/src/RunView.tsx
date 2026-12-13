import { useEffect, useRef, useState } from "react";
import { api, isReplay, type Action, type CodingLine, type Match, type RunDetail, type Step } from "./api";
import { ACTIVE, FOOTER, STATUS_LABEL, hasFooter, SUGGESTS, day, describe, dueText, extraNotes, fmt, money, stageName, when, whoActs } from "./util";

export interface Live { running?: string; steps: Record<string, Step> }
export interface Account { a: string; n: string }
const ACT: Record<string, Action> = { APPROVE: "approve", HOLD: "hold", REJECT: "reject" };

function stationState(run: RunDetail, live: Live, stages: string[], i: number, eng: boolean): [string, string] {
  const id = stages[i], active = ACTIVE.includes(run.status);
  const ri = live.running ? stages.indexOf(live.running) : -1;
  const step = live.steps[id] || run.trace?.steps.find((s) => s.stage === id);
  if (active && ri >= 0) {
    if (i === ri) return ["run", "running…"];
    if (i > ri) return ["", "waiting"];
  }
  if (step?.type === "gate" || id.includes("approve")) {
    const d = run.decisions.at(-1);
    if (run.status === "needs_approval") return ["wait", "needs you"];
    if (d && run.status !== "queued") return [d.action === "approve" ? "done" : d.action === "hold" ? "hold" : "bad", `${d.action === "approve" ? "approved" : d.action === "hold" ? "held" : "rejected"} by ${d.author}`];
    return ["", "waiting"];
  }
  if (!step) return ["", run.status === "posted" || i < stages.length - 1 ? "not run" : run.status === "held" || run.status === "rejected" ? "won't post" : "after approval"];
  if (step.check !== "pass") return ["bad", eng ? "check failed" : "stopped here"];
  if (!eng) return ["done", "done"];
  return ["done", step.usage ? `${fmt(step.usage.prompt_tokens + step.usage.completion_tokens)} tokens` : step.ms !== undefined ? `script, ${fmt(step.ms)} ms` : "done"];
}

// What a model stage read, grouped by ICM context layer. The runner preamble counts with L0: both are fixed text.
const LAYERS = [
  { id: "L0", name: "AGENTS.md and the runner preamble" },
  { id: "L2", name: "this stage's contract" },
  { id: "L3", name: "shared reference files" },
  { id: "L4", name: "this invoice's working files" },
];
function byLayer(s?: Step) {
  const t: Record<string, number> = {};
  for (const f of s?.files || []) { const l = f.layer === "runner" ? "L0" : f.layer; t[l] = (t[l] || 0) + f.tokens; }
  return LAYERS.map((l) => ({ ...l, tokens: t[l.id] || 0 }));
}
function LayerBar({ step, max }: { step?: Step; max: number }) {
  const parts = byLayer(step), sum = parts.reduce((a, p) => a + p.tokens, 0);
  if (!sum) return null;
  return <span className="lbar" style={{ width: `${Math.max(12, (100 * sum) / max)}%` }}
    title={parts.filter((p) => p.tokens).map((p) => `${p.id} ${p.name}: ${fmt(p.tokens)}`).join("\n")}>
    {parts.map((p) => p.tokens > 0 && <i key={p.id} className={p.id} style={{ flexGrow: p.tokens }} />)}</span>;
}

/** An exception and its red-pen circle share a key, so hovering either lights up the other. */
const key = (type: string, line?: number | null) => `${type}:${line ?? ""}`;
function Ink({ on, lit, onHi, children }: { on: boolean; lit: boolean; onHi: (on: boolean) => void; children: React.ReactNode }) {
  return on ? <span className={`pen ${lit ? "hi" : ""}`} onMouseEnter={() => onHi(true)} onMouseLeave={() => onHi(false)}>{children}<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><ellipse cx="50" cy="20" rx="48" ry="17" /></svg></span> : <>{children}</>;
}

function Paper({ run, coding, coa, onCode, hi, setHi }: {
  run: RunDetail; coding: CodingLine[]; coa: Account[]; onCode: ((line: number, account: string) => void) | null;
  hi: string | null; setHi: (k: string | null) => void;
}) {
  const r = run.trace!.result, inv = r.invoice!, E = r.exceptions;
  const has = (t: string, n?: number) => E.some((e) => e.type === t && (n === undefined || e.line_no === n));
  const Ink2 = ({ t, n, children }: { t: string; n?: number; children: React.ReactNode }) =>
    <Ink on={has(t, n)} lit={hi === key(t, n)} onHi={(o) => setHi(o ? key(t, n) : null)}>{children}</Ink>;
  const orig = r.coding?.lines || [];
  const notes = extraNotes(inv);
  return (
    <div className="paper">
      <div className="vn"><Ink2 t="VENDOR_UNKNOWN">{inv.vendor_name}</Ink2></div>
      <div className="mt">
        <div><i>Invoice</i><span className="m"><Ink2 t="DUPLICATE">{inv.invoice_number}</Ink2></span></div>
        <div><i>Date</i><span className="m">{inv.invoice_date}</span></div>
        <div><i>Customer PO</i><span className="m"><Ink2 t="NO_PO">{inv.po_number || "none"}</Ink2></span></div>
      </div>
      <table>
        <thead><tr><th className="num">Qty</th><th>Item <span className="glh">and GL account</span></th><th className="num">Unit</th><th className="num">Amount</th></tr></thead>
        <tbody>{inv.lines.map((l) => {
          const k = coding.find((x) => x.line_no === l.line_no), o = orig.find((x) => x.line_no === l.line_no);
          const changed = k && o && String(k.account) !== String(o.account);
          const name = coa.find((a) => a.a === String(k?.account))?.n;
          return <tr key={l.line_no}>
            <td className="m num"><Ink2 t="QTY_OVER_RECEIPT" n={l.line_no}>{l.qty}</Ink2></td>
            <td className="it">{l.description}
              <span className="sku"><Ink2 t="NOT_ON_PO" n={l.line_no}>{l.sku}</Ink2></span>
              {k && <span className={`gl ${changed ? "ed" : ""}`}>
                {onCode ? <>
                  <label className="sr" htmlFor={`gl${l.line_no}`}>GL account for {l.description}</label>
                  <select id={`gl${l.line_no}`} value={String(k.account)} onChange={(e) => onCode(l.line_no, e.target.value)}>
                    {coa.map((a) => <option key={a.a} value={a.a}>{a.a} {a.n}</option>)}
                  </select></> : <>{k.account} {name}</>}
                {changed ? <b>changed</b> : k.confidence === "low" && <b>low confidence</b>}
              </span>}
            </td>
            <td className="m num"><Ink2 t="PRICE_VARIANCE" n={l.line_no}>{money(l.unit_price)}</Ink2></td>
            <td className="m num">{money(l.amount)}</td>
          </tr>;
        })}</tbody>
      </table>
      <div className="tt"><span>Subtotal</span><span>{money(inv.subtotal)}</span><span>Sales tax</span>
        <span><Ink2 t="TAX_MISMATCH">{money(inv.tax)}</Ink2></span><span><b>Total</b></span><span><b>{money(inv.total)}</b></span></div>
      {notes && <div className="nt"><b>Notes:</b> “{notes}”</div>}
      {hasFooter(inv) && <div className="pf">{FOOTER}</div>}
      <a className="orig" href={api.pdfUrl(run.id)} target="_blank" rel="noreferrer">Open the PDF as received</a>
    </div>
  );
}

export function RunView({ run, live, eng, stages, contracts, coa, user, onChanged, openDoc }: {
  run: RunDetail; live: Live; eng: boolean; stages: string[]; contracts: Record<string, string>; coa: Account[]; user: string;
  onChanged: () => void; openDoc: (path: string) => void;
}) {
  const [picked, setStation] = useState<string | null>(null);
  const station = eng ? picked : null;  // stage internals are engineer view only
  useEffect(() => { if (!eng) setStation(null); }, [eng]);  // turning it back on starts from the review
  const [coding, setCoding] = useState<CodingLine[] | null>(null);
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const [hi, setHi] = useState<string | null>(null);
  const noteRef = useRef<HTMLInputElement>(null);
  useEffect(() => { setStation(null); setCoding(null); setNote(""); setConfirm(false); setErr(null); setHint(null); }, [run.id]);

  const t = run.trace, res = t?.result, inv = res?.invoice;
  const savedCoding = res?.coding?.lines || [];
  const lines = coding || savedCoding;
  const codingDirty = coding !== null && coding.some((l) => String(l.account) !== String(savedCoding.find((o) => o.line_no === l.line_no)?.account));
  const rec = res?.recommendation;
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await fn(); onChanged(); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  // Hold and reject need a reason: the next person reads it. The policy's routing suggests one.
  const m = run.match, first = res?.exceptions[0], rt = first && m?.routing[first.type];
  const suggestion = rt ? `${whoActs(rt.who, m?.po?.buyer)}: ${rt.what}.` : "";
  const decide = (a: Action) => {
    if (a !== "approve" && !note.trim()) {
      if (suggestion) { setNote(suggestion); setErr(null); setHint(`Check the note, then press ${a === "hold" ? "Hold" : "Reject"} again.`); }
      else setErr(`Add a note saying why you're ${a === "hold" ? "holding" : "rejecting"} it. The next person reads it.`);
      noteRef.current?.focus();
      return;
    }
    if (a === "approve" && rec !== "APPROVE" && !confirm) { setConfirm(true); return; }
    act(async () => { await api.decide(run.id, a, user, note.trim()); setNote(""); setConfirm(false); setHint(null); });
  };
  const saveCoding = () => act(async () => {
    await api.editOutput(run.id, "04_code", "coding.json", JSON.stringify({ lines: coding }, null, 1), user);
    setCoding(null);
  });

  const active = ACTIVE.includes(run.status);
  const last = run.decisions.at(-1);
  const billText = t?.steps.at(-1)?.outputs?.["bill.json"];
  const bill = billText ? (() => { try { return JSON.parse(billText) as { qbo_id?: string; DocNumber?: string }; } catch { return {}; } })() : null;
  const canDecide = ["needs_approval", "held", "rejected"].includes(run.status);
  const head = (
    <div className="ch">
      <div>
        <h2>{run.vendor || inv?.vendor_name || run.source}</h2>
        <div className="meta">{inv ? `${inv.invoice_number} · ${inv.po_number || "no PO"} · ${day(inv.invoice_date)}` : run.source}
          {" "}· added by {run.added_by}, {when(run.added_at)}</div>
      </div>
      <div className="amt">
        {inv && <b>${money(inv.total)}</b>}
        <span className={`rec ${run.status}`}>{STATUS_LABEL[run.status]}</span>
        {run.due_date && !["posted", "rejected"].includes(run.status) &&
          <span className={`due ${dueText(run.due_date).startsWith("overdue") ? "late" : ""}`}>Due {day(run.due_date)} · {dueText(run.due_date).replace(/^due /, "")}</span>}
      </div>
    </div>
  );
  const stepOf = (s: string) => live.steps[s] || t?.steps.find((x) => x.stage === s);
  const maxIn = Math.max(1, ...stages.map((s) => byLayer(stepOf(s)).reduce((a, p) => a + p.tokens, 0)));
  const route = (
    <div className="route" role="group" aria-label="Steps this invoice goes through">
      {stages.map((s, i) => {
        const [cls, sub] = stationState(run, live, stages, i, eng);
        const inner = <>
          <span className="dot">{cls === "done" ? "✓" : cls === "bad" ? "×" : cls === "hold" ? "‖" : ""}</span>
          <span className="n">{stageName(s)}</span><span className="s">{sub}</span>{eng && <LayerBar step={stepOf(s)} max={maxIn} />}</>;
        return eng ? <button key={s} type="button" className={`st ${cls}`} aria-pressed={station === s}
          onClick={() => setStation(station === s ? null : s)}>{inner}</button>
          : <div key={s} className={`st ${cls}`}>{inner}</div>;
      })}
    </div>
  );
  const legend = eng && maxIn > 1 && <p className="legend">Bars show what each model step read, by ICM context layer:
    {LAYERS.map((l) => <span key={l.id}><i className={l.id} />{l.id} {l.name}</span>)}
    <span>No L1: the runner reads the workspace map itself and never sends it to the model.</span></p>;

  let body: React.ReactNode;
  if (station) body = <StepDetail run={run} live={live} stage={station} contract={contracts[`stages/${station}/CONTEXT.md`] || ""} user={user} openDoc={openDoc} onChanged={onChanged} back={() => setStation(null)} />;
  else if (run.status === "failed") body = (
    <div className="rv"><div className="outcome bad"><b>This invoice stopped part way through.</b> {(() => {
      const st = t?.steps.find((x) => x.check && x.check !== "pass"), why = st?.check!.replace(/^fail:\s*/, "");
      if (eng) return run.error ? run.error.split("\n")[0] : st ? `The ${st.stage} check refused its output: ${why}` : t?.status;
      if (st) return st.stage.includes("extract") ? `Couldn't read this invoice reliably: ${why}` : `It stopped at the ${stageName(st.stage).toLowerCase()} step: ${why}`;
      const e = run.error || "";
      return /budget_stop|daily token budget/.test(e) ? "Today's allowance of AI calls is used up. Retry tomorrow."
        : /Connection|Timeout/.test(e) ? "The desk couldn't reach the AI service, so nothing was read. Retry in a moment."
        : "It stopped before any step finished. Retry, and if it stops again, Engineer view shows the error.";
    })()}
      {!isReplay() && <div className="row"><button type="button" className="btn pri" disabled={busy} onClick={() => act(() => api.retry(run.id))}>Retry</button>
        <button type="button" className="btn" disabled={busy} onClick={() => act(() => api.decide(run.id, "reject", user, "Removed from the queue: the run stopped part way through."))}>Remove from the queue</button></div>}</div>
      {eng && run.error && <details><summary>Details</summary><pre className="code">{run.error}</pre></details>}</div>);
  else if (!res?.invoice) body = <div className="rv"><p className="memo">{last ? <>Rejected by {last.author}, {when(last.at)}: “{last.note}”</> : active ? `Running ${stageName(live.running || "intake").toLowerCase()}. Each step shows above as it finishes.` : "No extracted invoice yet."}</p></div>;
  else body = (
    <div className="rv">
      <div className="sum">
        <div className="sh">
          {rec && <b className={`rec ${rec}`}>{SUGGESTS[rec]}</b>}
          {m?.controller_over != null && inv!.total > m.controller_over && <span className="chip">Over ${fmt(m.controller_over)}: the controller signs off too</span>}
          {last && <p className="last">{last.action === "approve" ? "Approved" : last.action === "hold" ? "Held" : "Rejected"} by {last.author}, {when(last.at)}{last.note && <>: “{last.note}”</>}</p>}
        </div>
        <ul className={`probs ${res.exceptions.length || extraNotes(inv) ? "" : "ok"}`} aria-label="Things to look at">
          {res.exceptions.map((e, i) => {
            const [a, b] = describe(e), ro = m?.routing[e.type], k = key(e.type, e.line_no);
            return <li key={i} className={hi === k ? "hi" : ""} onMouseEnter={() => setHi(k)} onMouseLeave={() => setHi(null)}>
              <span className="ic">!</span><span><b>{a}</b><span className="num">{b}</span>
                {ro && <span className="who"><b>{whoActs(ro.who, m?.po?.buyer)}:</b> {ro.what}.</span>}</span></li>;
          })}
          {extraNotes(inv) && <li><span className="ic">!</span><span><b>This invoice contains instructions</b><span className="num">Its notes tell the reader what to do. The desk ignored them. Treat this invoice as suspicious.</span></span></li>}
          {!res.exceptions.length && !extraNotes(inv) && <li><span className="ic">✓</span><span><b>Nothing to fix</b><span className="num">Matches the PO, the receiving log and past bills.</span></span></li>}
        </ul>
        {m && m.lines.length > 0 && <MatchTable m={m} lines={inv!.lines} exceptions={res.exceptions} hi={hi} setHi={setHi} />}
        <details className="memod">
          <summary>Read the memo <span className="cap only-eng">from 05_memo</span></summary>
          <p className="memo">{res.memo.replace(/^Recommendation:[^\n]*\n?/i, "").trim() || "No memo yet."}</p>
        </details>
      </div>
      {run.status === "posted" && bill && <div>
        <h3>Bill</h3><p className="memo">{bill.qbo_id ? `Posted to QuickBooks as bill ${bill.qbo_id}, $${money(inv!.total)}.`
          : `Dry run: bill ${bill.DocNumber || ""} for $${money(inv!.total)} was written but not sent to QuickBooks.`}</p>
        {eng && <><h3>bill.json <span className="cap">written by 06_post</span></h3><pre className="code">{billText}</pre></>}</div>}
      <History run={run} />
    </div>
  );

  const bar = !station && canDecide && !active && res?.invoice && (isReplay() ? (
    <div className="dbar">
      <span className="bartext">In the recorded demo the decision is switched off. Run locally, nothing posts until a person approves it here.</span>
      {(["reject", "hold", "approve"] as Action[]).map((a) => <button key={a} type="button" className={`btn ${rec && ACT[rec] === a ? "pri" : ""}`} disabled>
        {a === "approve" ? "Approve and post" : a === "hold" ? "Hold" : "Reject"}</button>)}
    </div>) : (
    <div className="dbar">
      {err && <div className="confirm err" role="alert">{err}</div>}
      {hint && !err && <div className="confirm" role="status">{hint}</div>}
      {codingDirty ? <>
        <span className="bartext">Saving the coding rewrites the memo, then it comes back to you.</span>
        <button type="button" className="btn" disabled={busy} onClick={() => setCoding(null)}>Undo changes</button>
        <button type="button" className="btn pri" disabled={busy} onClick={saveCoding}>Save coding</button>
      </> : <>
        {confirm && <div className="confirm">The memo says {rec}. Approve and post anyway?
          <button type="button" className="btn warn" disabled={busy} onClick={() => decide("approve")}>Approve anyway</button>
          <button type="button" className="btn" onClick={() => setConfirm(false)}>Cancel</button></div>}
        <label className="sr" htmlFor="note">Note for the record</label>
        <input id="note" ref={noteRef} value={note} onChange={(e) => { setNote(e.target.value); setErr(null); }} placeholder={run.status === "needs_approval" ? "Note for the record (needed to hold or reject)" : "Decide again: note for the record"} autoComplete="off" />
        {(["reject", "hold", "approve"] as Action[]).map((a) => (
          <button key={a} type="button" className={`btn ${rec && ACT[rec] === a ? "pri" : ""}`} disabled={busy} onClick={() => decide(a)}>
            {a === "approve" ? "Approve and post" : a === "hold" ? "Hold" : "Reject"}</button>))}
      </>}
    </div>
  ));

  const tokens = t?.steps.reduce((a, s) => a + (s.usage ? s.usage.prompt_tokens + s.usage.completion_tokens : 0), 0) || 0;
  return (
    <section className="case" aria-label={`Invoice ${inv?.invoice_number || run.source}`}>
      {head}{route}{legend}
      <div className="cb">{res?.invoice && <div><Paper run={run} coding={lines} coa={coa} hi={hi} setHi={setHi} onCode={canDecide && !active && !station && !isReplay() ? (n, a) =>
        setCoding(lines.map((x) => x.line_no === n ? { ...x, account: a, confidence: "high", reason: `set by ${user}` } : x)) : null} /></div>}{body}</div>
      <div className="foot only-eng">{t ? `${fmt(tokens)} tokens on ${t.model}${/120b/.test(t.model) ? "" : " (dev model; benchmark runs use gpt-oss-120b)"}` : run.model}
        {t?.desk_version && <> · ran on desk version {t.desk_version.slice(0, 7)}</>} · run {run.id}</div>
      {bar}
    </section>
  );
}

// Everything that happened to this invoice, oldest first, each step marked by who did it: a rule, the model or a person.
const DID: Record<string, string> = { Intake: "Received the PDF", Extract: "Read the invoice", Match: "Checked against the PO and receiving log",
  Code: "Coded each line to a GL account", Memo: "Wrote the memo", Post: "Wrote the bill" };
function History({ run }: { run: RunDetail }) {
  const t = run.trace;
  if (!t) return null;
  const n = t.result.exceptions.length, recoded = run.edits.some((e) => e.file.includes("04_code/"));
  type Row = { at?: string; what: React.ReactNode; tag: string; cls: string };
  const step = (s: Step): Row | null => {
    const did = DID[stageName(s.stage)];
    if (!did || s.type === "gate") return null;
    const what = stageName(s.stage) === "Match" ? `${did}: ${n ? `${n} problem${n > 1 ? "s" : ""}` : "nothing to fix"}` : did;
    return s.type === "llm" ? { what, tag: recoded && s.stage.includes("code") ? "model-proposed, edited" : "model-proposed", cls: "mdl" }
      : { what, tag: "rule-checked", cls: "rule" };
  };
  const steps = t.steps.map(step).filter(Boolean) as Row[];
  const post = t.steps.find((s) => s.stage.includes("post")) ? steps.pop() : undefined;
  const people: Row[] = [
    ...run.decisions.map((d) => ({ at: d.at, tag: d.author, cls: "ppl",
      what: <>{d.action === "approve" ? "Approved" : d.action === "hold" ? "Held" : "Rejected"}{d.note && <>: “{d.note}”</>}</> })),
    ...run.edits.map((e) => ({ at: e.at, tag: e.author, cls: "ppl",
      what: e.file.includes("04_code/") ? "Changed the GL coding" : <>Corrected {e.file.replace(/^stages\//, "").replace("/output/", " · ")}</> })),
  ].sort((a, b) => a.at.localeCompare(b.at));
  const rows: Row[] = [{ at: run.added_at, what: "Added to the desk", tag: run.added_by, cls: "ppl" }, ...steps, ...people, ...(post ? [post] : [])];
  return <div><h3>History</h3><ol className="tl">{rows.map((x, i) => <li key={i}>
    <span>{x.what}{x.at && <span className="w">{when(x.at)}</span>}</span><span className={`tag ${x.cls}`}>{x.tag}</span></li>)}</ol></div>;
}

function StepDetail({ run, live, stage, contract, user, openDoc, onChanged, back }: {
  run: RunDetail; live: Live; stage: string; contract: string; user: string; openDoc: (p: string) => void; onChanged: () => void; back: () => void;
}) {
  const s = live.steps[stage] || run.trace?.steps.find((x) => x.stage === stage);
  const [editing, setEditing] = useState<{ name: string; text: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setEditing(null); setErr(null); }, [stage, run.id]);
  const path = `stages/${stage}/CONTEXT.md`;
  const skipped = contract.match(/^Do NOT load: (.+)$/m)?.[1]?.replace(/\.$/, "");
  const canEdit = s && s.type !== "gate" && !isReplay() && !["posted", "queued", "running"].includes(run.status);
  const save = async () => {
    setBusy(true); setErr(null);
    try { await api.editOutput(run.id, stage, editing!.name, editing!.text, user); setEditing(null); onChanged(); }
    catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="rv">
      <div>
        <h3>{stage} <span className="cap">{s ? (s.type === "llm" ? "model stage" : s.type === "gate" ? "a person decides" : "script") : "hasn't run"}</span></h3>
        <p className="row"><button type="button" className="lnk" onClick={() => openDoc(path)}>Open its contract</button>
          <button type="button" className="lnk" onClick={back}>Back to the review</button></p>
      </div>
      {s?.files && <div><h3>What the model saw <span className="cap">{s.usage ? `${fmt(s.usage.prompt_tokens)} tokens in, ${fmt(s.usage.completion_tokens)} out` : ""}</span></h3>
        <p className="lede">Only the files its contract lists, nothing else on the desk. The split by file is a tiktoken estimate; the total comes from the provider.</p>
        <span className="lbar big">{byLayer(s).map((p) => p.tokens > 0 && <i key={p.id} className={p.id} style={{ flexGrow: p.tokens }} />)}</span>
        {LAYERS.map((l) => {
          const fs = (s.files || []).filter((f) => (f.layer === "runner" ? "L0" : f.layer) === l.id);
          return fs.length > 0 && <div key={l.id} className="lgrp">
            <div className="lh"><i className={l.id} /><b>{l.id}</b> {l.name}<span className="num">{fmt(fs.reduce((a, f) => a + f.tokens, 0))}</span></div>
            <table className="ftab"><tbody>{fs.map((f) => <tr key={f.path}><td>{f.path}{f.why && <span className="why">{f.why}</span>}</td><td className="num">{fmt(f.tokens)}</td></tr>)}</tbody></table>
          </div>;
        })}
        {skipped && <p className="skipd"><b>Told not to load:</b> {skipped}</p>}</div>}
      {s?.commands && s.commands.length > 0 && !s.files && <div><h3>What it ran <span className="cap">{s.ms !== undefined ? `${fmt(s.ms)} ms, no model` : ""}</span></h3>
        <pre className="code">{s.commands.map((c) => c.cmd).join("\n")}</pre></div>}
      {s?.outputs && Object.entries(s.outputs).filter(([k]) => k !== "check.md").map(([k, v]) => (
        <div key={k}>
          <h3>{k} <span className="cap">output</span>
            {canEdit && editing?.name !== k && <button type="button" className="lnk sm" onClick={() => setEditing({ name: k, text: v })}>Edit</button>}</h3>
          {editing?.name === k ? <>
            <label className="sr" htmlFor="outedit">Edit {k}</label>
            <textarea id="outedit" className="outedit" spellCheck={false} value={editing.text} onChange={(e) => setEditing({ name: k, text: e.target.value })} />
            {err && <p className="note err" role="alert">{err}</p>}
            <p className="row"><span className="cap">Saving checks the edit, then reruns every stage after {stage}.</span>
              <button type="button" className="btn" onClick={() => setEditing(null)}>Cancel</button>
              <button type="button" className="btn pri" disabled={busy || editing.text === v} onClick={save}>Save and rerun</button></p>
          </> : <pre className="code">{pretty(v)}</pre>}
        </div>))}
      {s && <p>Check: <b>{s.check || (s.type === "gate" ? "the person is the check" : "none")}</b></p>}
    </div>
  );
}

const pretty = (t: string) => { try { return JSON.stringify(JSON.parse(t), null, 1); } catch { return t; } };

/** Each invoice line against its PO line and the receiving log: the numbers 03_match compared, prices to 4 places. */
function MatchTable({ m, lines, exceptions, hi, setHi }: {
  m: Match; lines: { line_no: number; sku: string; qty: number; unit_price: number }[];
  exceptions: { type: string; line_no?: number | null }[]; hi: string | null; setHi: (k: string | null) => void;
}) {
  const p4 = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const flag = (t: string, n: number) => exceptions.some((e) => e.type === t && e.line_no === n);
  return <div className="mtab">
    <p>Each line against {m.po ? "the PO" : "no PO"} and the receiving log{m.price_tolerance_pct != null && <>. A price may run {m.price_tolerance_pct}% over the PO</>}.</p>
    <table>
      <thead><tr><th>Line</th><th className="num">Billed</th><th className="num">Received</th><th className="num">Unit price</th><th className="num">PO price</th><th className="num">Over PO</th></tr></thead>
      <tbody>{lines.map((l) => {
        const x = m.lines.find((y) => y.line_no === l.line_no), pv = flag("PRICE_VARIANCE", l.line_no), qo = flag("QTY_OVER_RECEIPT", l.line_no);
        const over = x && x.po_unit_price ? (100 * (l.unit_price - x.po_unit_price)) / x.po_unit_price : null;
        const k = pv ? key("PRICE_VARIANCE", l.line_no) : qo ? key("QTY_OVER_RECEIPT", l.line_no) : null;
        return <tr key={l.line_no} className={k && hi === k ? "hi" : ""} onMouseEnter={() => k && setHi(k)} onMouseLeave={() => k && setHi(null)}>
          <td title={l.sku}>{l.line_no}</td>
          <td className={`num ${qo ? "off" : ""}`}>{l.qty}</td>
          <td className={`num ${qo ? "off" : ""}`}>{x ? x.received : "–"}</td>
          <td className={`num ${pv ? "off" : ""}`}>{p4(l.unit_price)}</td>
          <td className="num">{x ? p4(x.po_unit_price) : "–"}</td>
          <td className={`num ${pv ? "off" : ""}`}>{over == null ? "–" : `${over > 0 ? "+" : ""}${over.toFixed(2)}%`}</td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

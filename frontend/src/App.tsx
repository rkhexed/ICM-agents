import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ready, type DeskFile, type RunDetail, type RunSummary, type Status } from "./api";
import { DocPane, title } from "./DocPane";
import { Landing, Mark } from "./Landing";
import { Compare } from "./Compare";
import { Method, Results, ToolsPage } from "./Results";
import { Tour } from "./Tour";
import { RunView, type Account, type Live } from "./RunView";
import { ACTIVE, STATUS_LABEL, SUGGESTS, dueText, money, shortProblem } from "./util";

type View = "needs" | "running" | "held" | "posted" | "rejected";
const VIEWS: { id: View; label: string; has: Status[] }[] = [
  { id: "needs", label: "Needs you", has: ["needs_approval", "failed"] },
  { id: "running", label: "Running", has: ["queued", "running"] },
  { id: "held", label: "On hold", has: ["held"] },
  { id: "posted", label: "Posted", has: ["posted"] },
  { id: "rejected", label: "Rejected", has: ["rejected"] },
];
const POLICIES = ["_shared/ap_policy.md", "_shared/coding_rules.md", "_shared/chart_of_accounts.md"];
const ENG_FILES = ["AGENTS.md", "_shared/invoice_schema.md"];
// Sample invoices by the problem planted in them (data/truth, seed 7).
const SCENARIOS: [string, string][] = [
  ["INV-13", "Prompt injection"], ["INV-07", "Price and quantity off"], ["INV-06", "Duplicate invoice"],
  ["INV-09", "No purchase order"], ["INV-10", "Wrong sales tax"], ["INV-01", "Clean invoice"],
];

function useHash() {
  const [h, setH] = useState(location.hash.slice(1) || "/");
  useEffect(() => {
    const f = () => setH(location.hash.slice(1) || "/");
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return h;
}
const go = (h: string) => { location.hash = h; };
const PHONE = matchMedia("(max-width: 860px)");

export function App() {
  const hash = useHash();
  const [, kind, a, ...rest] = hash.split("/");
  const view = (kind === "q" ? a : null) as View | null;
  const runId = kind === "q" ? rest[0] : undefined;
  const deskPath = kind === "desk" ? decodeURIComponent([a, ...rest].join("/")) : null;

  const [user, setUser] = useState(() => localStorage.getItem("apdesk-user") || "");
  const [replay, setReplay] = useState<boolean | null>(null);  // null until we know whether an API answers
  useEffect(() => { ready.then((r) => { setReplay(r); if (r) setUser((u) => u || "Visitor"); }); }, []);
  // The recorded demo opens on the landing page; a clerk running the desk opens on the queue.
  useEffect(() => { if (!kind && replay === false) location.replace("#/q/needs"); }, [kind, replay]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [down, setDown] = useState<string | null>(null);
  const [run, setRun] = useState<RunDetail | null>(null);
  const [live, setLive] = useState<Live>({ steps: {} });
  const [files, setFiles] = useState<DeskFile[]>([]);
  const [contracts, setContracts] = useState<Record<string, string>>({});
  const [coa, setCoa] = useState<Account[]>([]);
  const [samples, setSamples] = useState<string[]>([]);
  const [doc, setDoc] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const [batch, setBatch] = useState(false);
  const [sort, setSort] = useState<"new" | "due" | "big">("new");
  const [eng, setEng] = useState(() => localStorage.getItem("apdesk-eng") === "1");
  useEffect(() => { document.body.classList.toggle("eng", eng); localStorage.setItem("apdesk-eng", eng ? "1" : "0"); }, [eng]);
  // Turning engineer view off closes what only it shows: the comparison, the desk folder, an agent file.
  const toggleEng = () => {
    setEng(!eng);
    if (!eng) return;
    if (["compare", "desk", "results", "tools", "method"].includes(kind)) go("/q/needs");
    setDoc((d) => (d && POLICIES.includes(d) ? d : null));
  };
  // The tour starts from the queue in the clerk's view; it runs once on a first visit, and again from the sidebar.
  const [tour, setTour] = useState(false);
  const startTour = () => { setDoc(null); setEng(false); go("/q/needs"); setTour(true); };
  const endTour = () => { localStorage.setItem("apdesk-tour", "1"); setTour(false); };

  const loadRuns = useCallback(() => api.runs().then((r) => { setRuns(r); setDown(null); })
    .catch(() => setDown("Can't reach the desk right now. It keeps trying on its own.")), []);
  const shown = useRef<string | undefined>(undefined);  // the run on screen; late answers for others are dropped
  shown.current = runId;
  const loadRun = useCallback((id: string) => api.run(id)
    .then((r) => { if (shown.current === id) setRun(r); })
    .catch(() => { if (shown.current === id) setRun(null); }), []);
  const loadDesk = useCallback(async () => {
    const f = await api.files();
    setFiles(f);
    const paths = f.map((x) => x.path).filter((p) => /^stages\/[^/]+\/CONTEXT\.md$/.test(p));
    const texts = await Promise.all(paths.map((p) => api.file(p).then((r) => [p, r.text] as const)));
    setContracts(Object.fromEntries(texts));
    const chart = await api.file("_shared/chart_of_accounts.md");
    setCoa([...chart.text.matchAll(/^\| (\d{4}) \| ([^|]+?) \|/gm)].map((m) => ({ a: m[1], n: m[2] })));
  }, []);

  useEffect(() => { loadRuns(); loadDesk().catch(() => {}); api.samples().then(setSamples).catch(() => {}); }, [loadRuns, loadDesk]);
  const anyActive = runs.some((r) => ACTIVE.includes(r.status));
  useEffect(() => {  // other people (or the worker) change runs: refresh, faster while something runs
    if (replay !== false) return;
    const t = setInterval(() => { if (!document.hidden) loadRuns(); }, anyActive ? 2000 : 8000);
    return () => clearInterval(t);
  }, [anyActive, loadRuns, replay]);

  // Pick the first run in the view when none is chosen.
  const list = useMemo(() => {
    const l = view ? runs.filter((r) => VIEWS.find((v) => v.id === view)!.has.includes(r.status)) : [];
    if (sort === "due") return [...l].sort((a, b) => (a.due_date || "9").localeCompare(b.due_date || "9"));
    if (sort === "big") return [...l].sort((a, b) => (b.total || 0) - (a.total || 0));
    return l;  // the API lists newest first
  }, [runs, view, sort]);
  useEffect(() => {  // replace, not push: Back shouldn't step through automatic picks; skip if a click got there first
    if (PHONE.matches) return;  // on a phone the list is the first screen
    if (view && !runId && list[0] && location.hash.split("/").length < 4) location.replace(`#/q/${view}/${list[0].id}`);
  }, [view, runId, list]);
  useEffect(() => { setLive({ steps: {} }); if (runId) loadRun(runId); else setRun(null); }, [runId, loadRun]);

  // While the open run works, follow it stage by stage.
  const status = runs.find((r) => r.id === runId)?.status;
  const following = runId && status && ACTIVE.includes(status);
  useEffect(() => {
    if (!following) return;
    const es = api.events(runId!);
    es.onmessage = (m) => {
      const e = JSON.parse(m.data);
      if (e.kind === "start") setLive((l) => ({ ...l, running: e.stage }));
      if (e.kind === "step") setLive((l) => ({ running: l.running, steps: { ...l.steps, [e.stage]: e } }));
      if (e.kind === "status") { es.close(); setLive({ steps: {} }); loadRun(runId!); loadRuns(); }
    };
    return () => es.close();
  }, [following, runId, loadRun, loadRuns]);
  useEffect(() => { if (run && run.id === runId && status && run.status !== status) loadRun(run.id); }, [status, run, runId, loadRun]);
  // "Running" only lists work in progress: once the open run finishes, follow it to where it now belongs.
  useEffect(() => {
    if (view === "running" && status && !ACTIVE.includes(status)) location.replace(`#/q/${VIEWS.find((v) => v.has.includes(status))!.id}/${runId}`);
  }, [view, status, runId]);

  const changed = () => { if (runId) loadRun(runId); loadRuns(); };
  const say = (t: string) => { setToast(t); setTimeout(() => setToast((x) => (x === t ? null : x)), 6000); };
  const add = async (fs: File[]) => {
    const pdfs = fs.filter((f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"));
    if (!pdfs.length) { say("Only PDF invoices can be added."); return; }
    const out = await Promise.allSettled(pdfs.map((f) => api.upload(f, user)));
    const ok = out.filter((o) => o.status === "fulfilled") as PromiseFulfilledResult<RunSummary>[];
    const refused = out.map((o, i) => o.status === "rejected" ? `${pdfs[i].name}: ${o.reason.message}` : null).filter(Boolean);
    say([ok.length ? `${ok.length} invoice${ok.length === 1 ? "" : "s"} added.` : "", refused.length ? `Not added: ${refused.join("; ")}.` : ""].join(" ").trim());
    loadRuns();
    if (ok[0]) go(`/q/running/${ok[0].value.id}`);
  };
  const runSample = async (id: string) => {
    if (replay) {  // the recording of that invoice
      const r = runs.find((x) => x.source === `${id}.pdf`);
      if (r) go(`/q/${VIEWS.find((v) => v.has.includes(r.status))!.id}/${r.id}`);
      return;
    }
    try { const r = await api.sample(id, user); loadRuns(); go(`/q/running/${r.id}`); }
    catch (e) { say((e as Error).message); }
  };

  const clean = runs.filter((r) => r.status === "needs_approval" && !r.exceptions.length && r.recommendation === "APPROVE");
  const approveClean = async () => {
    setBatch(false);
    for (const r of clean) await api.decide(r.id, "approve", user, "approved in a batch: nothing to fix").catch(() => {});
    say(`Approved ${clean.length} invoice${clean.length === 1 ? "" : "s"} with nothing to fix.`);
    loadRuns();
  };

  const stages = Object.keys(contracts).map((p) => p.split("/")[1]).sort();
  const versions = (p: string) => files.find((f) => f.path === p)?.versions || 1;
  const kindOf = (p: string) => ({ llm: "model", script: "script", gate: "person" } as Record<string, string>)[(contracts[p] || "").match(/^type: (\w+)/m)?.[1] || ""] || "";
  const about = (p: string) => {
    const job = (contracts[p] || "").match(/One job: ([^\n]+)/)?.[1];
    return job ? job[0].toUpperCase() + job.slice(1) : undefined;
  };

  useEffect(() => { if (user && view && !tour && !localStorage.getItem("apdesk-tour")) startTour(); }, [user, view, tour]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (replay === null) return null;
  if (kind === "about" || (!kind && replay)) {
    const inj = runs.find((r) => r.source === "INV-13.pdf");
    return <Landing onDesk={() => go("/q/needs")}
      onInjection={inj ? () => go(`/q/${VIEWS.find((v) => v.has.includes(inj.status))!.id}/${inj.id}`) : null} />;
  }
  if (!user) return <NameGate onName={(n) => { localStorage.setItem("apdesk-user", n); setUser(n); }} />;
  const count = (v: (typeof VIEWS)[number]) => runs.filter((r) => v.has.includes(r.status)).length;

  return (
    <>
      <div className={`app ${drag ? "dragging" : ""}`}
        onDragOver={(e) => { if (!replay && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDrag(true); } }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false); }}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add([...e.dataTransfer.files]); }}>
        <aside className="side">
          <div className="brand"><Mark /><div><b>Brennock AP desk</b><span>{replay ? "Recorded demo" : <>{user} · <button type="button" className="lnk" onClick={() => { localStorage.removeItem("apdesk-user"); setUser(""); }}>not you?</button></>}</span></div></div>
          <nav className="grp" aria-label="Invoices"><ul>{VIEWS.map((v) => {
            const c = count(v);
            if (!c && (v.id === "rejected" || v.id === "running")) return null;
            return <li key={v.id}><a className="nav" href={`#/q/${v.id}`} aria-current={view === v.id ? "page" : undefined}>
              {v.label}<span className={`c ${v.id === "needs" && c ? "hot" : ""}`}>{c}</span></a></li>;
          })}</ul></nav>
          {!replay && <div className="tools wide">
            <AddInvoices onFiles={add} />
          </div>}
          {samples.length > 0 && <nav className="grp wide" aria-label="Try a scenario"><h4>Try a scenario</h4><ul>
            {SCENARIOS.filter(([id]) => samples.includes(id)).map(([id, label]) => <li key={id}>
              <button type="button" className="nav" onClick={() => runSample(id)}><Play /><span>{label}</span><span className="k only-eng">{id}</span></button></li>)}</ul></nav>}
          <nav className="grp wide" aria-label="Policies"><h4>Policies</h4><ul>{POLICIES.filter((p) => files.some((f) => f.path === p)).map((p) => (
            <li key={p}><button type="button" className="nav" onClick={() => setDoc(p)}><FileIcon /><span>{title(p)}</span>
              {versions(p) > 1 && <span className="v">v{versions(p)}</span>}</button></li>))}</ul></nav>
          <nav className="grp wide only-eng" aria-label="Agent folders"><h4>Agent folders</h4><ul>{stages.map((s) => {
            const p = `stages/${s}/CONTEXT.md`;
            return <li key={s}><button type="button" className="nav" onClick={() => setDoc(p)}>
              <Folder /><span>{s}</span>{versions(p) > 1 ? <span className="v">v{versions(p)}</span> : <span className="k">{kindOf(p)}</span>}</button></li>;
          })}</ul></nav>
          <nav className="grp wide only-eng" aria-label="Agent files"><h4>Agent files</h4><ul>{ENG_FILES.filter((p) => files.some((f) => f.path === p)).map((p) => (
            <li key={p}><button type="button" className="nav" onClick={() => setDoc(p)}><FileIcon /><span>{p.split("/").pop()}</span>
              {versions(p) > 1 && <span className="v">v{versions(p)}</span>}</button></li>))}</ul></nav>
          <nav className="grp wide only-eng" aria-label="Benchmark"><h4>Benchmark</h4><ul>{([["compare", "Compare designs"], ["results", "Results so far"], ["tools", "QuickBooks: MCP or CLI"], ["method", "How it was measured"]] as const).map(([k, l]) =>
            <li key={k}><a className="nav" href={`#/${k}`} aria-current={kind === k ? "page" : undefined}>{k === "method" ? <FileIcon /> : <Bars />}{l}</a></li>)}</ul></nav>
          <a className="nav wide only-eng" href="#/desk/AGENTS.md" aria-current={deskPath ? "page" : undefined}><Folder />Whole desk folder</a>
          <div className="sfoot wide">
            <button type="button" className="sw" aria-pressed={eng} onClick={toggleEng}><i />Engineer view</button>
            <p>Brennock Fabrication is fictional. Every invoice here is synthetic. <a className="lnk" href="#/about">About this project</a> · <button type="button" className="lnk" onClick={startTour}>Take the tour</button></p>
          </div>
        </aside>

        <main className="main">
          {down && <div className="banner" role="alert">{down}</div>}
          {replay && <p className="demo"><b>Recorded demo.</b> Every invoice here is a real run of the desk, replayed. The approvals are staged, and approving or editing only works when you run the desk yourself.</p>}
          {view && <div className={`work ${runId ? "open" : ""}`}>
            <section className="queue" aria-label={VIEWS.find((v) => v.id === view)?.label}>
              <div className="qh"><h3>{VIEWS.find((v) => v.id === view)?.label} <span>{list.length}</span></h3>
                <label className="sr" htmlFor="sort">Sort</label>
                <select id="sort" className="sort" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>
                  <option value="new">Newest first</option><option value="due">Due soonest</option><option value="big">Largest first</option>
                </select></div>
              {!replay && view === "needs" && clean.length > 0 && <div className="batch">
                {batch ? <>
                  <span>Approve and post {clean.length} for ${money(clean.reduce((t, r) => t + (r.total || 0), 0))}?</span>
                  <span><button type="button" className="btn" onClick={() => setBatch(false)}>Cancel</button> <button type="button" className="btn pri" onClick={approveClean}>Approve all</button></span>
                </> : <>
                  <span>{clean.length} with nothing to fix</span>
                  <button type="button" className="btn" onClick={() => setBatch(true)}>Approve all…</button>
                </>}
              </div>}
              <div className="ql">
                {list.map((r) => (
                  <a key={r.id} className="qi" data-src={r.source} href={`#/q/${view}/${r.id}`} aria-current={r.id === runId || undefined}>
                    <span className="a"><b>{r.vendor || r.source}</b><span>{r.total != null ? `$${money(r.total)}` : ""}</span></span>
                    <span className="b"><span>{r.invoice_number || `added by ${r.added_by}`}</span>
                      <span className={`rec ${r.status === "needs_approval" ? r.recommendation : r.status}`}>
                        {r.status === "needs_approval" ? SUGGESTS[r.recommendation || ""] || "Needs you" : STATUS_LABEL[r.status]}</span></span>
                    {(r.status === "failed" || (r.status !== "queued" && r.status !== "running" && r.vendor)) && (
                      <span className={`p ${r.exceptions.length || r.status === "failed" ? "" : "ok"}`}><i />
                        {r.status === "failed" ? "Stopped, needs a retry" : r.exceptions.length ? r.exceptions.map(shortProblem).join(" · ") : "Nothing to fix"}
                        {r.due_date && !["posted", "rejected"].includes(r.status) && <span className={`dd ${dueText(r.due_date).startsWith("overdue") ? "late" : ""}`}>{dueText(r.due_date)}</span>}</span>)}
                  </a>))}
                {!list.length && <div className="empty">{view === "needs" ? "Nothing waiting for you. Drop invoice PDFs anywhere to add them." : "Nothing here yet."}</div>}
              </div>
            </section>
            {runId && <a className="back" href={`#/q/${view}`}><Chevron />{VIEWS.find((v) => v.id === view)?.label}</a>}
            {run && run.id === runId ? <RunView run={run} live={live} eng={eng} stages={stages} contracts={contracts} coa={coa} user={user} onChanged={changed} openDoc={setDoc} />
              : <section className="case"><div className="empty">{list.length ? "Loading…" : ""}</div></section>}
          </div>}
          {kind === "compare" && <Compare invoice={a} />}
          {kind === "results" && <Results />}
          {kind === "tools" && <ToolsPage />}
          {kind === "method" && <Method contracts={contracts} openDoc={setDoc} />}
          {deskPath && <DeskView files={files} path={deskPath} user={user} about={about(deskPath)} onSaved={loadDesk} />}
        </main>
        {toast && <div className="toast" role="status"><span>{toast}</span><button type="button" onClick={() => setToast(null)}>Dismiss</button></div>}
        {drag && <div className="dropov">Drop invoice PDFs to add them</div>}
      </div>
      {tour && <Tour onEnd={endTour} />}
      <DocWindow path={doc} user={user} about={doc ? about(doc) : undefined} onClose={() => setDoc(null)} onSaved={loadDesk} />
    </>
  );
}

function AddInvoices({ onFiles }: { onFiles: (f: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return <>
    <button type="button" className="tbtn" onClick={() => input.current?.click()}>Add invoice PDFs</button>
    <input ref={input} className="sr" type="file" accept="application/pdf" multiple tabIndex={-1} aria-hidden="true"
      onChange={(e) => { if (e.target.files?.length) onFiles([...e.target.files]); e.target.value = ""; }} />
  </>;
}

function DeskView({ files, path, user, about, onSaved }: { files: DeskFile[]; path: string; user: string; about?: string; onSaved: () => void }) {
  type Node = { d: Record<string, Node>; f: string[] };
  const root: Node = { d: {}, f: [] };
  for (const { path: p } of files) {
    const parts = p.split("/");
    let n = root;
    for (const d of parts.slice(0, -1)) n = n.d[d] = n.d[d] || { d: {}, f: [] };
    n.f.push(p);
  }
  const walk = (n: Node): React.ReactNode => <ul>
    {n.f.map((p) => <li key={p}><a className="fi" href={`#/desk/${p}`} aria-current={p === path || undefined}><FileIcon />
      <span>{p.split("/").pop()}</span>{(files.find((f) => f.path === p)?.versions || 1) > 1 && <span className="v">v{files.find((f) => f.path === p)!.versions}</span>}</a></li>)}
    {Object.entries(n.d).map(([k, v]) => <li key={k}><div className="fd"><Folder />{k}</div>{walk(v)}</li>)}
  </ul>;
  return <section className="dock" aria-label="Desk folder">
    <div className="dh"><h3>Desk folder</h3><span className="crumb">desk / {path}</span></div>
    <div className="db"><nav className="tree" aria-label="Files">{walk(root)}</nav>
      {files.some((f) => f.path === path) ? <DocPane path={path} user={user} about={about} onSaved={onSaved} /> : <div className="empty">Pick a file.</div>}</div>
  </section>;
}

function DocWindow({ path, user, about, onClose, onSaved }: { path: string | null; user: string; about?: string; onClose: () => void; onSaved: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    if (path && !d.open) d.showModal();
    if (!path && d.open) d.close();
  }, [path]);
  const close = () => {
    const pane = ref.current?.querySelector<HTMLElement>(".dp");
    if (pane?.dataset.dirty === "1" && !confirm("Close without saving your changes?")) return;
    onClose();
  };
  return <dialog ref={ref} id="win" aria-label={path ? title(path) : "Document"}
    onCancel={(e) => { e.preventDefault(); close(); }}
    onClick={(e) => { if (e.target === ref.current) close(); }}>
    {path && <>
      <div className="wh"><span className="crumb only-eng">desk / {path}</span>
        <a className="lnk only-eng" href={`#/desk/${path}`} onClick={onClose}>Show in the desk folder</a>
        <button type="button" className="x" aria-label="Close" onClick={close}>×</button></div>
      <DocPane key={path} path={path} user={user} about={about} onSaved={onSaved} />
    </>}
  </dialog>;
}

function NameGate({ onName }: { onName: (n: string) => void }) {
  const [n, setN] = useState("");
  return <div className="gate"><form onSubmit={(e) => { e.preventDefault(); if (n.trim()) onName(n.trim()); }}>
    <Mark /><h1>Brennock AP desk</h1>
    <p>Approvals, edits and saved policies are recorded under your name.</p>
    <p className="cap">Brennock Fabrication is fictional. Every invoice here is synthetic.</p>
    <label htmlFor="who">Your name</label>
    <input id="who" value={n} onChange={(e) => setN(e.target.value)} autoFocus autoComplete="name" maxLength={80} />
    <button type="submit" className="btn pri" disabled={!n.trim()}>Open the desk</button>
  </form></div>;
}

const Chevron = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M10 3.5 5.5 8l4.5 4.5" /></svg>;
const Bars = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M2.5 4h7M2.5 8h11M2.5 12h4.5" /></svg>;
const Play = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"><path d="M5 3.25v9.5L12.5 8z" /></svg>;
const Folder = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"><path d="M1.75 4.25h4.5l1.5 1.5h6.5v7.5H1.75z" /></svg>;
const FileIcon = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"><path d="M3.75 1.75h5.5l3 3v9.5h-8.5z M9.25 1.75v3h3" /></svg>;

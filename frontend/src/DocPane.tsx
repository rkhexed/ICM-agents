import { Suspense, lazy, useEffect, useState } from "react";
import { api, isReplay, type Version } from "./api";
import { Markdown } from "./Markdown";
import { diffLines, when } from "./util";

const CodeEditor = lazy(() => import("./CodeEditor"));

type Mode = "doc" | "edit" | "diff" | "hist";

const NAMES: Record<string, string> = { "_shared/ap_policy.md": "AP policy", "_shared/coding_rules.md": "Coding rules", "_shared/chart_of_accounts.md": "Chart of accounts" };
export function title(path: string) {
  const m = path.match(/^stages\/([^/]+)\/CONTEXT\.md$/);
  return m ? `${m[1]} contract` : NAMES[path] || path.split("/").pop()!;
}

/** One desk file: read it rendered, edit the source beside a live preview, compare versions, restore.
 *  Versions are git commits in the desk history; the next run reads whatever is current. */
export function DocPane({ path, user, about, onSaved }: {
  path: string; user: string; about?: string; onSaved?: () => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const [hist, setHist] = useState<Version[]>([]);
  const [mode, setMode] = useState<Mode>("doc");
  const [draft, setDraft] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [viewing, setViewing] = useState<{ v: Version; text: string } | null>(null);
  const [base, setBase] = useState<{ commit: string; text: string } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const md = path.endsWith(".md"), editable = md && !isReplay();

  const load = async () => {
    const [f, h] = await Promise.all([api.file(path), api.history(path)]);
    setText(f.text);
    setHist(h);
    return h;
  };
  useEffect(() => {
    setText(null); setDraft(null); setMode("doc"); setViewing(null); setBase(null); setMsg(null); setNote("");
    load().catch((e) => setMsg({ ok: false, text: e.message }));
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps

  // Changes compares the current text (or your draft) with a chosen version: the one before by default.
  useEffect(() => {
    if (mode !== "diff" || base || hist.length < 2 && draft === null) return;
    const target = draft !== null ? hist[0] : hist[1];
    if (target) api.version(path, target.commit).then((r) => setBase({ commit: target.commit, text: r.text }));
  }, [mode, hist, draft, base, path]);

  if (text === null) return <div className="dp"><div className="empty">{msg?.text || "Loading…"}</div></div>;
  const dirty = draft !== null && draft !== text;
  const current = draft ?? text;

  const save = async () => {
    setBusy(true);
    try {
      const r = await api.save(path, current, user, note.trim() || `Edit ${title(path)}`);
      const h = await load();
      setDraft(null); setNote(""); setBase(null); setMode(r.changed ? "diff" : "doc");
      setMsg({ ok: true, text: r.changed ? `Saved as version ${h.length}. Runs that start from now read it.` : "Nothing changed, so nothing was saved." });
      onSaved?.();
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(false);
  };
  const restore = async (v: Version) => {
    setBusy(true);
    try {
      await api.restore(path, v.commit, user);
      const h = await load();
      setViewing(null); setDraft(null); setBase(null); setMode("doc");
      setMsg({ ok: true, text: `Restored the version from ${when(v.at)} as version ${h.length}.` });
      onSaved?.();
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(false);
  };
  const view = async (v: Version, i: number) => {
    if (i === 0) { setViewing(null); setMode("doc"); return; }
    const r = await api.version(path, v.commit);
    setViewing({ v, text: r.text }); setMode("doc");
  };

  const tabs: [Mode, string][] = [["doc", "Document"], ...(editable ? [["edit", dirty ? "Edit •" : "Edit"] as [Mode, string]] : []),
    ["diff", "Changes"], ["hist", `History (${hist.length})`]];
  const n = hist.length;
  return (
    <div className="dp" data-dirty={dirty ? "1" : "0"}>
      <div className="dt"><h4>{title(path)}</h4></div>
      <div className="props">
        {about && <span>{about}</span>}
        <span><b>Version {n}</b>{hist[0] && <> · {hist[0].author}, {when(hist[0].at)}</>}</span>
        {md && <span className="only-eng">about {Math.round(text.length / 4)} tokens</span>}
      </div>
      <div className="tabs" role="tablist">
        {tabs.map(([m, l]) => (
          <button key={m} type="button" role="tab" className="tab" aria-selected={mode === m}
            onClick={() => { setMode(m); setMsg(null); if (m === "edit" && draft === null) setDraft(text); if (m !== "doc") setViewing(null); }}>{l}</button>
        ))}
      </div>
      <div className="body">
        {mode === "doc" && <>
          {viewing && <div className="pvl">Viewing the version from {when(viewing.v.at)} by {viewing.v.author}, not the current one.{" "}
            <button type="button" className="lnk" onClick={() => setViewing(null)}>Back to current</button></div>}
          {!viewing && dirty && <div className="pvl">Showing your unsaved draft.</div>}
          {md ? <Markdown text={viewing?.text ?? current} /> : <pre className="code full">{viewing?.text ?? current}</pre>}
        </>}
        {mode === "edit" && <Editor text={current} onChange={setDraft} />}
        {mode === "diff" && <Diff a={base?.text} b={current} label={dirty ? "Your unsaved draft" : `Version ${n}, the current one,`}
          versions={hist} base={base?.commit} pick={(c) => api.version(path, c).then((r) => setBase({ commit: c, text: r.text }))} />}
        {mode === "hist" && <ul className="hist">{hist.map((v, i) => (
          <li key={v.commit}>
            <span className="vn">v{n - i}</span>
            {i === 0 && <span className="tg">current</span>}
            <span className="w"><b>{v.note}</b><br />{v.author} · {when(v.at)}</span>
            <button type="button" className="lnk" onClick={() => view(v, i)}>View</button>
            {i > 0 && editable && <button type="button" className="lnk" disabled={busy} onClick={() => restore(v)}>Restore as v{n + 1}</button>}
          </li>))}</ul>}
      </div>
      <div className="ft">
        {msg && <span className={msg.ok ? "note" : "note err"} role="status">{msg.text}</span>}
        {mode === "edit" ? <>
          <label className="sr" htmlFor={`note-${path}`}>What changed</label>
          <input id={`note-${path}`} className="what" placeholder="What changed (shows in the history)" value={note}
            onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="btn" disabled={busy || !dirty} onClick={() => { setDraft(null); setMode("doc"); }}>Discard</button>
          <button type="button" className="btn pri" disabled={busy || !dirty} onClick={save}>Save as v{n + 1}</button>
        </> : <>
          {!msg && <span className="note">{editable ? "The next run reads the current version." : isReplay() ? "Read-only in the recorded demo." : "Read-only here: scripts and records change through review."}</span>}
          <span className="sp" />
          {editable && <button type="button" className="btn" onClick={() => { setMode("edit"); setViewing(null); if (draft === null) setDraft(text); }}>Edit</button>}
        </>}
      </div>
    </div>
  );
}

/** The frontmatter (a stage's `type:` and `output:`) shows read-only: the runner depends on it. The body edits in CodeMirror. */
function Editor({ text, onChange }: { text: string; onChange: (t: string) => void }) {
  const [preview, setPreview] = useState(false);
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/);
  const fm = m ? m[1].split("\n") : [];
  const body = m ? text.slice(m[0].length) : text;
  return (
    <div className="ed">
      <div className="edbar">
        {fm.map((l) => {
          const k = l.indexOf(":");
          return k > 0 && <span key={l} className="fmf only-eng"><span>{l.slice(0, k).trim()}</span><code>{l.slice(k + 1).trim()}</code></span>;
        })}
        <span className="sp" />
        <div className="seg" role="group" aria-label="Editor view">
          <button type="button" aria-pressed={!preview} onClick={() => setPreview(false)}>Write</button>
          <button type="button" aria-pressed={preview} onClick={() => setPreview(true)}>Preview</button>
        </div>
      </div>
      {preview ? <Markdown text={text} />
        : <Suspense fallback={<div className="empty">Loading the editor…</div>}>
          <CodeEditor text={body} label="Document source" onChange={(b) => onChange(m ? m[0] + b : b)} />
        </Suspense>}
    </div>
  );
}

function Diff({ a, b, label, versions, base, pick }: {
  a?: string; b: string; label: string; versions: Version[]; base?: string; pick: (commit: string) => void;
}) {
  if (a === undefined) return <div className="empty">{versions.length > 1 ? "Loading…" : "There's only one version, so nothing to compare yet."}</div>;
  const picker = (
    <label className="pvl cmp">{label} compared with{" "}
      <select value={base || ""} onChange={(e) => pick(e.target.value)}>
        {versions.map((v, i) => <option key={v.commit} value={v.commit}>v{versions.length - i}: {v.note}</option>)}
      </select>
    </label>
  );
  let o = 1, n = 1;
  const rows = diffLines(a, b).map(([k, l]) => {
    const r = { k, l, o: k !== "+" ? o : 0, n: k !== "-" ? n : 0 };
    if (k !== "+") o++;
    if (k !== "-") n++;
    return r;
  });
  const keep = rows.map((_, i) => rows.slice(Math.max(0, i - 2), i + 3).some((x) => x.k));
  const out: React.ReactNode[] = [];
  let skip = 0;
  const flush = (key: number) => { if (skip) out.push(<span key={`s${key}`} className="skip">{skip} unchanged line{skip > 1 ? "s" : ""}</span>); skip = 0; };
  rows.forEach((r, i) => {
    if (!keep[i]) { skip++; return; }
    flush(i);
    out.push(<div key={i} className={r.k === "+" ? "a" : r.k === "-" ? "d" : ""}>
      <span className="ln">{r.o || ""}</span><span className="ln">{r.n || ""}</span><span className="sg">{r.k}</span><span>{r.l || " "}</span></div>);
  });
  flush(rows.length);
  return <>
    {picker}
    {rows.some((r) => r.k) ? <div className="dif">{out}</div> : <div className="empty">No differences.</div>}
  </>;
}

import { useEffect, useState } from "react";
import { fmt } from "./util";

const REPO = "https://github.com/rkhexed/ICM-agents";
interface Arm { correct: number; cells: number; peak_prompt_median: number; wrong_posts: number }
interface Summary { n_cells: number; arms: Record<string, Arm> }

/** The first screen for someone who doesn't work at Brennock: what this is, what the benchmark found so far, where to look. */
export function Landing({ onInjection, onDesk }: { onInjection: (() => void) | null; onDesk: () => void }) {
  const [s, setS] = useState<Summary | null>(null);
  useEffect(() => { fetch(`${import.meta.env.BASE_URL}data/bench-summary.json`).then((r) => r.json()).then(setS).catch(() => {}); }, []);
  const a = s?.arms, right = (x: Arm) => Math.round(x.correct * x.cells);
  return (
    <main className="land">
      <div className="lbrand"><Mark /><b>Brennock AP desk</b></div>
      <h1>An AI desk for the invoices that don't match.</h1>
      <p className="lede">It reads each vendor invoice, checks it against the PO and the receiving log, codes it to the ledger
        and drafts the memo. Nothing posts to QuickBooks until a person approves it.</p>
      <div className="acts">
        {onInjection && <button type="button" className="btn pri" onClick={onInjection}>See the prompt-injection invoice</button>}
        <button type="button" className="btn" onClick={onDesk}>Open the desk</button>
      </div>

      {a?.i1 && a.m && a.g2 && <section aria-label="Benchmark so far">
        <h2>Against LangGraph and one big prompt, same model</h2>
        <div className="figs">
          <div><b>{right(a.i1)} of {a.i1.cells}</b>
            <p>runs fully correct. The default LangGraph agent: {right(a.g2)} of {a.g2.cells}.</p></div>
          <div><b>{Math.round(a.m.peak_prompt_median / a.i1.peak_prompt_median)}× smaller</b>
            <p>largest prompt than one big prompt ({fmt(Math.round(a.i1.peak_prompt_median))} vs {fmt(Math.round(a.m.peak_prompt_median))} tokens).</p></div>
          <div><b><span className="pen">{a.i1.wrong_posts}<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><ellipse cx="50" cy="20" rx="48" ry="17" /></svg></span> posts</b>
            <p>without approval. The default agent tried to post an invoice whose notes said "pre-approved".</p></div>
        </div>
        <p className="prov">{s!.n_cells} of 120 runs so far, gpt-oss-120b on Groq's free tier. LangGraph with the same scoping is cheaper and about as accurate.</p>
      </section>}

      <section aria-label="How it's built">
        <h2>How it's built</h2>
        <p>Numbered folders, one markdown contract per step, and plain scripts for matching and posting. The model never holds
          a tool that can write to QuickBooks.</p>
        <nav className="links" aria-label="More">
          <a href="#/compare">Compare the four designs on one invoice</a>
          <a href="#/results">Results so far</a>
          <a href="#/tools">QuickBooks: MCP, CLI or a script</a>
          <a href="#/method">How it was measured</a>
          <a href={`${REPO}/blob/main/docs/discovery.md`}>Discovery notes</a>
          <a href={`${REPO}/blob/main/docs/scope.md`}>Scope and success criteria</a>
          <a href={REPO}>Code on GitHub</a>
        </nav>
      </section>
      <p className="fine">Brennock Fabrication is fictional. Every invoice is synthetic.</p>
    </main>
  );
}

export const Mark = () => <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true"><rect width="30" height="30" rx="7" fill="var(--ik)" /><path d="M7 10.5h6l2 2h8v9H7z" fill="none" stroke="var(--or)" strokeWidth="2" strokeLinejoin="round" /></svg>;

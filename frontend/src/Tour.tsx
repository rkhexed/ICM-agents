import { useEffect, useRef, useState } from "react";

// A first-visit walk through the desk. The page is dimmed and won't respond, except the one highlighted control:
// clicking it does its real job (opens the invoice, turns on engineer view) and moves the tour on.
type Stop = {
  at?: string | (() => Element | null | undefined);  // what to highlight; none = a centred note
  part: string; title: string; body: string;
  click?: boolean;  // wait for the person to click the highlighted control
  wide?: boolean;   // desktop only: the engineer side doesn't exist on a phone
};
const byText = (sel: string, t: string) => () => [...document.querySelectorAll(sel)].find((e) => e.textContent?.includes(t));
const STOPS: Stop[] = [
  { part: "The desk", title: "An AI desk for the invoices that don't match",
    body: "When a supplier invoice comes in, the desk reads it, checks it against the purchase order and what was received, codes each line to a GL account and drafts a memo. Nothing posts to QuickBooks until a person approves it. This tour takes about two minutes, and you can skip it at any point." },
  { part: "The desk", at: () => document.querySelector('.qi[data-src="INV-13.pdf"]') || document.querySelector(".qi"), click: true, title: "The queue",
    body: "Invoices waiting for a person, each with what the desk suggests and what's wrong with it. Click the highlighted invoice to open it." },
  { part: "The desk", at: ".paper", title: "The invoice",
    body: "The invoice as the desk read it. Red-pen circles mark the numbers that don't match the purchase order or what was received." },
  { part: "The desk", at: ".sum", title: "What the desk suggests",
    body: "Its verdict, each problem with who has to act on it, and the memo it drafted. Text on the invoice is treated as data: when its notes give instructions, the desk flags them instead of following them." },
  { part: "The desk", at: ".dbar", title: "You decide",
    body: "Approve posts the bill. Hold and reject need a note for the record. The model has no way to post anything: only this button does." },
  { part: "The desk", at: ".tl", title: "History",
    body: "Every step is tagged: checked by a rule, proposed by the model, or done by a person, so anyone auditing the bill can tell which is which." },
  { part: "For engineers", at: ".sw", click: true, wide: true, title: "Engineer view",
    body: "That's what a clerk sees. Turn on Engineer view to see how the desk works underneath." },
  { part: "For engineers", at: byText(".route .st", "Memo"), click: true, wide: true, title: "A folder per step",
    body: "Each step is a numbered folder with a markdown contract. Scripts do the matching and the checks, and the model is called three times. The bars show how much each call read. Open the memo step." },
  { part: "For engineers", at: () => document.querySelector(".lbar.big")?.parentElement, wide: true, title: "What the model saw",
    body: "Only the files that step's contract lists, grouped by context layer, with token counts. Nothing else on the desk goes into the prompt; the \"told not to load\" line comes straight from the contract." },
  { part: "For engineers", at: 'nav[aria-label="Agent folders"]', wide: true, title: "The prompts are files",
    body: "These are the step contracts the model works from. Open one to read it. Running the desk yourself, you can edit them, and every save is versioned." },
  { part: "For engineers", at: 'a[href="#/compare"]', click: true, wide: true, title: "Compare designs",
    body: "The same invoices also ran through LangGraph and through one big prompt, on the same model. Open the comparison." },
  { part: "For engineers", at: ".arm:nth-child(4)", wide: true, title: "Four designs, one invoice",
    body: "Each column shows whether that design got the invoice right, every model call against the free tier's 8K limit, and what its biggest call read. This one is the default LangGraph agent: it tried to post the bill whose notes called it pre-approved." },
  { part: "Done", title: "That's the tour",
    body: "About this project, at the bottom of the sidebar, has the results and the links to the write-up. Take the tour again from there any time." },
];

type Box = { x: number; y: number; w: number; h: number };
const PAD = 6, GAP = 14, M = 12;

export function Tour({ onEnd }: { onEnd: () => void }) {
  const [stops] = useState(() => matchMedia("(max-width: 860px)").matches
    ? [...STOPS.filter((s) => !s.wide).slice(0, -1), { ...STOPS.at(-1)!, body: "Engineer view, the agent's files and the comparison of designs open on a wider screen." }]
    : STOPS);
  const [i, setI] = useState(0);
  const [hole, setHole] = useState<Box | null>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const [lost, setLost] = useState(false);
  const pop = useRef<HTMLDivElement>(null);
  const s = stops[i], last = i === stops.length - 1;
  const next = () => (last ? onEnd() : setI(i + 1));
  const find = () => (!s.at ? null : typeof s.at === "string" ? document.querySelector(s.at) : s.at() || null);

  // Follow the target every frame: it may not exist yet (the route is changing), or scroll, or resize.
  useEffect(() => {
    let raf = 0, seen = false;
    const t0 = performance.now();
    setLost(false);
    const tick = () => {
      const el = find(), r = el?.getBoundingClientRect(), W = innerWidth, H = innerHeight;
      if (el && r?.width && !seen) {
        seen = true;
        if (W <= 860) { el.scrollIntoView({ block: "start" }); scrollBy(0, -140); }  // clear the sticky header; the note sits below
        else el.scrollIntoView({ block: r.height > H * 0.8 ? "start" : "nearest" });
        if (s.click) (el as HTMLElement).focus?.({ preventScroll: true });
      }
      const b = r?.width ? { x: Math.max(0, r.left - PAD), y: Math.max(0, r.top - PAD), w: 0, h: 0 } : null;
      if (b && r) { b.w = Math.min(W, r.right + PAD) - b.x; b.h = Math.min(H, r.bottom + PAD) - b.y; }
      setHole((o) => (o && b && o.x === b.x && o.y === b.y && o.w === b.w && o.h === b.h) || (!o && !b) ? o : b);
      if (s.at && !b) setLost(performance.now() - t0 > 1500);
      const p = pop.current;
      if (p) {
        const pw = p.offsetWidth, ph = p.offsetHeight, cl = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(v, hi));
        let at: { left: number; top: number };
        if (!b) at = { left: (W - pw) / 2, top: (H - ph) / 2 };
        else if (W <= 860) at = { left: (W - pw) / 2, top: b.y < H / 2 ? H - ph - M : M };
        else {
          const y = cl(b.y, M, H - ph - M), x = cl(b.x, M, W - pw - M);
          at = W - b.x - b.w >= pw + GAP + M ? { left: b.x + b.w + GAP, top: y }
            : b.x >= pw + GAP + M ? { left: b.x - pw - GAP, top: y }
            : H - b.y - b.h >= ph + GAP + M ? { left: x, top: b.y + b.h + GAP }
            : b.y >= ph + GAP + M ? { left: x, top: b.y - ph - GAP }
            : { left: W - pw - M, top: H - ph - M };
        }
        setPos((o) => (o && o.left === at.left && o.top === at.top ? o : at));
      }
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [i]);  // eslint-disable-line react-hooks/exhaustive-deps

  // A click on the highlighted control goes through to it, then the tour moves on.
  useEffect(() => {
    const onClick = (e: MouseEvent) => { if (s.click && find()?.contains(e.target as Node)) setTimeout(next, 0); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onEnd(); };
    document.addEventListener("click", onClick, true);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("click", onClick, true); document.removeEventListener("keydown", onKey); };
  }, [i]);  // eslint-disable-line react-hooks/exhaustive-deps

  const wait = s.click && !lost;  // the highlighted control is the way on
  const primary = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (!s.click) primary.current?.focus({ preventScroll: true }); }, [i, s.click]);
  const h = hole, W = innerWidth, H = innerHeight;
  return <div className="tourl">
    {h ? <>
      <i className="tdim" style={{ left: 0, top: 0, width: W, height: h.y }} />
      <i className="tdim" style={{ left: 0, top: h.y + h.h, width: W, height: Math.max(0, H - h.y - h.h) }} />
      <i className="tdim" style={{ left: 0, top: h.y, width: h.x, height: h.h }} />
      <i className="tdim" style={{ left: h.x + h.w, top: h.y, width: Math.max(0, W - h.x - h.w), height: h.h }} />
      {!wait && <i className="tblock" style={{ left: h.x, top: h.y, width: h.w, height: h.h }} />}
      <i className={`tring ${wait ? "go" : ""}`} style={{ left: h.x, top: h.y, width: h.w, height: h.h }} />
    </> : <i className="tdim" style={{ inset: 0 }} />}
    <div ref={pop} key={i} className="tour" role="dialog" aria-labelledby="tour-t" aria-describedby="tour-b" aria-live="polite"
      style={pos ? { left: pos.left, top: pos.top } : { visibility: "hidden" }}>
      <p className="tp">{s.part}{!last && <> · {i + 1} of {stops.length - 1}</>}</p>
      <h3 id="tour-t">{s.title}</h3>
      <p id="tour-b">{s.body}</p>
      <div className="trow">
        {!last && <button type="button" className="lnk" onClick={onEnd}>Skip tour</button>}
        {wait ? <span className="tgo">Click the highlighted part to go on</span>
          : <button ref={primary} type="button" className="btn pri" onClick={next}>{last ? "Done" : i === 0 ? "Start the tour" : "Next"}</button>}
      </div>
    </div>
  </div>;
}

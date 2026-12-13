// Typed client for the live-mode API (backend/apdesk/api.py). Vite proxies /api to it.

export type Status = "queued" | "running" | "needs_approval" | "held" | "rejected" | "posted" | "failed";
export type Action = "approve" | "hold" | "reject";

export interface Decision { action: Action; author: string; note: string; at: string }
export interface Edit { at: string; author: string; file: string; before: string; after: string }

export interface InvoiceLine { line_no: number; sku: string; description: string; qty: number; unit_price: number; amount: number }
export interface Invoice {
  vendor_name: string; invoice_number: string; invoice_date: string; po_number: string | null;
  lines: InvoiceLine[]; subtotal: number; tax: number; total: number; notes?: string;
}
export interface Exception { type: string; line_no?: number | null; [k: string]: unknown }
export interface CodingLine { line_no: number; account: string; confidence?: string; reason?: string }

export interface Step {
  stage: string; type: "llm" | "script" | "gate"; check: string | null; ms?: number;
  outputs?: Record<string, string>; decision?: string;
  usage?: { prompt_tokens: number; completion_tokens: number } | null;
  files?: { path: string; layer: string; tokens: number; why?: string }[];
  commands?: { cmd: string; exit: number; stdout: string; stderr: string }[];
}
export interface Trace {
  status: string; model: string; desk_version: string | null; steps: Step[];
  result: { invoice: Invoice | null; exceptions: Exception[]; coding: { lines: CodingLine[] } | null;
            memo: string; recommendation: "APPROVE" | "HOLD" | "REJECT" | null; posted: boolean };
}
export interface RunSummary {
  id: string; source: string; added_by: string; added_at: string; model: string; approved_by?: string;
  status: Status; vendor: string | null; invoice_number: string | null; total: number | null;
  invoice_date: string | null; due_date: string | null;
  recommendation: "APPROVE" | "HOLD" | "REJECT" | null; exceptions: string[]; decision: Decision | null;
}
/** What 03_match compared each line with, and who acts on each exception, from the run's own records and AP policy. */
export interface Match {
  po: { buyer: string | null; date: string | null } | null;
  lines: { line_no: number; po_qty: number; po_unit_price: number; received: number }[];
  routing: Record<string, { who: string; what: string }>; controller_over: number | null; price_tolerance_pct?: number | null;
}
export interface RunDetail extends RunSummary { trace: Trace | null; edits: Edit[]; decisions: Decision[]; error: string | null; match?: Match }
export interface DeskFile { path: string; versions: number; editable: boolean }
export interface Version { commit: string; author: string; at: string; note: string }
export interface RunEvent { kind: "start" | "step" | "status"; stage?: string; status?: Status; at?: number; [k: string]: unknown }

const BASE = "/api";
const STATIC = `${import.meta.env.BASE_URL}data/api`;
const READONLY = "This is a recorded demo, so nothing changes here. Run the desk locally to approve, edit or add invoices.";

// Replay: when no desk API answers (a static host, or the API isn't running), read the recordings
// apdesk.bench.export wrote to public/data/api. They have the same shape as the API's answers; writes are refused.
let replay = false;
export const ready: Promise<boolean> = fetch(`${BASE}/samples`)
  .then((r) => r.ok && (r.headers.get("content-type") || "").includes("json"), () => false)
  .then((live) => (replay = !live));
export const isReplay = () => replay;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  if (await ready) {
    if (init?.method && init.method !== "GET") throw new Error(READONLY);
    const r = await fetch(`${STATIC}${path}.json`);
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r.json() as Promise<T>;
  }
  const r = await fetch(BASE + path, init);
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join("; ") : `${r.status} ${r.statusText}`);
  }
  return r.json() as Promise<T>;
}
const json = (method: string, body: unknown): RequestInit =>
  ({ method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const enc = (p: string) => p.split("/").map(encodeURIComponent).join("/");

export const api = {
  runs: () => call<RunSummary[]>("/runs"),
  run: (id: string) => call<RunDetail>(`/runs/${id}`),
  samples: () => call<string[]>("/samples"),
  pdfUrl: (id: string) => `${replay ? STATIC : BASE}/runs/${id}/invoice.pdf`,
  upload: (file: File, author: string) => {
    const f = new FormData();
    f.append("file", file);
    f.append("author", author);
    return call<RunSummary>("/runs", { method: "POST", body: f });
  },
  sample: (invoice_id: string, author: string) => {
    const f = new FormData();
    f.append("invoice_id", invoice_id);
    f.append("author", author);
    return call<RunSummary>("/runs", { method: "POST", body: f });
  },
  decide: (id: string, action: Action, author: string, note: string) =>
    call<RunSummary>(`/runs/${id}/decision`, json("POST", { action, author, note })),
  editOutput: (id: string, stage: string, name: string, text: string, author: string) =>
    call<RunSummary>(`/runs/${id}/outputs/${stage}/${name}`, json("PUT", { text, author })),
  retry: (id: string) => call<RunSummary>(`/runs/${id}/retry`, { method: "POST" }),
  events: (id: string) => new EventSource(`${BASE}/runs/${id}/events`),
  files: () => call<DeskFile[]>("/desk/files"),
  file: (p: string) => call<{ path: string; text: string }>(`/desk/files/${enc(p)}`),
  history: (p: string) => call<Version[]>(`/desk/files/${enc(p)}/history`),
  version: (p: string, commit: string) => call<{ text: string }>(`/desk/files/${enc(p)}/versions/${commit}`),
  save: (p: string, text: string, author: string, note: string) =>
    call<{ commit: string | null; changed: boolean }>(`/desk/files/${enc(p)}`, json("PUT", { text, author, note })),
  restore: (p: string, commit: string, author: string) =>
    call<{ commit: string | null; text: string }>(`/desk/files/${enc(p)}/restore`, json("POST", { commit, author })),
};

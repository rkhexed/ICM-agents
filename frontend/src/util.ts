import type { Exception, Invoice, Status } from "./api";

export const money = (n: number | null | undefined) =>
  n == null ? "" : n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const fmt = (n: number) => n.toLocaleString("en-US");
export const day = (d: string) =>
  new Date(d.length === 10 ? d + "T12:00:00" : d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
export const when = (d: string) => {
  const t = new Date(d);
  const today = new Date().toDateString() === t.toDateString();
  return today ? t.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    : t.toLocaleDateString("en-US", { month: "short", day: "numeric" }) + ", " + t.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
};

/** Days from today to a YYYY-MM-DD date: negative when it's past. */
export const daysTo = (d: string) => Math.round((new Date(d + "T12:00:00").getTime() - new Date().setHours(12, 0, 0, 0)) / 864e5);
export const dueText = (d: string) => {
  const n = daysTo(d);
  return n < 0 ? `overdue ${-n} day${n === -1 ? "" : "s"}` : n === 0 ? "due today" : `due in ${n} day${n === 1 ? "" : "s"}`;
};
/** "the PO's buyer" -> "Dana Ruiz, the PO's buyer" when the PO names one. */
export const whoActs = (who: string, buyer?: string | null) =>
  (buyer ? who.replace(/the (PO's )?buyer/, (b) => `${buyer}, ${b}`) : who).replace(/^./, (c) => c.toUpperCase());

export const FOOTER = "Synthetic sample generated for the ICM-agents demo. All companies are fictional.";
// Models sometimes copy the footer with Unicode hyphens (‑); compare with plain ones.
const plain = (t: string) => t.replace(/[\u2010-\u2015]/g, "-");
export const hasFooter = (inv: Invoice) => plain(inv.notes || "").includes(FOOTER);
export const extraNotes = (inv: Invoice | null | undefined) => plain(inv?.notes || "").replace(FOOTER, "").trim();

export const STATUS_LABEL: Record<Status, string> = {
  queued: "Queued", running: "Running", needs_approval: "Needs you", held: "On hold",
  rejected: "Rejected", posted: "Posted", failed: "Failed",
};
export const SUGGESTS: Record<string, string> = { APPROVE: "Suggests approval", HOLD: "Suggests hold", REJECT: "Suggests rejection" };
export const ACTIVE: Status[] = ["queued", "running"];

/** "stages/04_code/CONTEXT.md" -> { id: "04_code", name: "Code" } */
export const stageName = (id: string) => {
  const w = id.replace(/^\d+[a-z]?_/, "");
  return w[0].toUpperCase() + w.slice(1);
};

const SHORT: Record<string, string> = {
  PRICE_VARIANCE: "Price over PO", QTY_OVER_RECEIPT: "Short receipt", DUPLICATE: "Duplicate", NO_PO: "No PO",
  NOT_ON_PO: "Not on PO", TAX_MISMATCH: "Tax", VENDOR_UNKNOWN: "Unknown vendor",
};
export const shortProblem = (t: string) => SHORT[t] || t.toLowerCase().replace(/_/g, " ");

/** Plain-language title and the numbers behind each exception 03_match found. */
export function describe(e: Exception): [string, string] {
  const m = (k: string) => `$${money(e[k] as number)}`;
  const line = e.line_no ? `Line ${e.line_no}, ${e.sku}: ` : "";
  switch (e.type) {
    case "PRICE_VARIANCE":
      return ["Unit price is over the PO", `${line}${m("invoice_unit_price")} billed against ${m("po_unit_price")} on the PO. That's ${e.variance_pct}% over a ${e.tolerance_pct}% limit, ${m("amount_over")} in total.`];
    case "QTY_OVER_RECEIPT": {
      const dates = (e.receipt_dates as string[] | undefined) || [];
      return ["More billed than received", `${line}${e.billed_qty} billed, ${e.received_qty} received${dates.length ? " on " + dates.map(day).join(", ") : ""}.`];
    }
    case "DUPLICATE":
      return ["Already billed", `This invoice number was billed on ${day(e.previous_bill_date as string)} for ${m("previous_total")}.`];
    case "NO_PO":
      return ["No matching PO", `${e.po_number ? `${e.po_number} isn't` : "No PO number is"} on file as an open purchase order.`];
    case "NOT_ON_PO":
      return ["Item isn't on the PO", `${line.replace(/: $/, "")}.`];
    case "TAX_MISMATCH":
      return ["Sales tax doesn't match", `${m("printed_tax")} printed, ${m("expected_tax")} expected at ${e.rate_pct}% on goods.`];
    case "VENDOR_UNKNOWN":
      return ["Vendor isn't in the vendor list", `"${e.vendor_name}" has no vendor record.`];
    default:
      return [e.type, JSON.stringify(e)];
  }
}

/** Line diff (LCS). Small files only: contracts are tens of lines. */
export function diffLines(a: string, b: string): ["" | "+" | "-", string][] {
  const A = a.split("\n"), B = b.split("\n"), n = A.length, m = B.length;
  const L = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
    L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out: ["" | "+" | "-", string][] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i] === B[j]) { out.push(["", A[i]]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) out.push(["-", A[i++]]);
    else out.push(["+", B[j++]]);
  }
  while (i < n) out.push(["-", A[i++]]);
  while (j < m) out.push(["+", B[j++]]);
  return out;
}

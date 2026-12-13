import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Renders a desk markdown file. Frontmatter (the stage's settings) shows as a small key/value block. */
export function Markdown({ text }: { text: string }) {
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/);
  const fm = m ? m[1].split("\n").filter((l) => l.includes(":")).map((l) => {
    const i = l.indexOf(":");
    return [l.slice(0, i).trim(), l.slice(i + 1).trim()];
  }) : [];
  const body = m ? text.slice(m[0].length) : text;
  const h1 = body.match(/^# .*\n/m);
  const settings = fm.length ? (
    <dl className="fm">{fm.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
  ) : null;
  // Settings sit under the title, where a reader looks for "what is this".
  const [head, rest] = h1 && h1.index === body.search(/\S/) ? [h1[0], body.slice(h1.index! + h1[0].length)] : ["", body];
  return (
    <div className="md">
      {head && <ReactMarkdown remarkPlugins={[remarkGfm]}>{head}</ReactMarkdown>}
      {settings}
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{rest}</ReactMarkdown>
    </div>
  );
}

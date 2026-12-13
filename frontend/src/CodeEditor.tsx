// The markdown source editor. Loaded on demand (DocPane imports it lazily), so the queue never pays for it.
import { useEffect, useRef } from "react";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { EditorState } from "@codemirror/state";
import { EditorView, drawSelection, highlightActiveLine, highlightActiveLineGutter, keymap, lineNumbers } from "@codemirror/view";
import { tags as t } from "@lezer/highlight";

// Prose stays in the UI face; only inline code and code blocks go monospace.
const style = HighlightStyle.define([
  { tag: t.heading1, fontSize: "1.3em", fontWeight: "700" },
  { tag: [t.heading2, t.heading3, t.heading4], fontWeight: "700" },
  { tag: t.strong, fontWeight: "700" },
  { tag: t.emphasis, fontStyle: "italic" },
  { tag: t.monospace, fontFamily: "var(--code)", fontSize: ".88em", color: "var(--ot)" },
  { tag: [t.processingInstruction, t.meta, t.contentSeparator], color: "var(--mu)" },
  { tag: t.list, color: "var(--mu)" },
  { tag: [t.link, t.url], color: "var(--ot)", textDecoration: "underline" },
  { tag: t.quote, color: "var(--mu)", fontStyle: "italic" },
]);

const theme = EditorView.theme({
  "&": { height: "100%", fontSize: "14.5px", background: "var(--sf)", color: "var(--ik)" },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": { fontFamily: "var(--ui)", lineHeight: "1.65" },
  ".cm-content": { padding: "16px 0 40px", maxWidth: "86ch", caretColor: "var(--or)" },
  ".cm-line": { padding: "0 22px 0 14px" },
  ".cm-gutters": { background: "var(--sf)", color: "var(--mu)", border: "0", fontFamily: "var(--code)", fontSize: "11.5px", opacity: ".7" },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 4px 0 14px", lineHeight: "24px" },
  ".cm-activeLine, .cm-activeLineGutter": { background: "color-mix(in srgb, var(--ik) 4%, transparent)" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": { background: "color-mix(in srgb, var(--or) 24%, transparent) !important" },
  ".cm-cursor": { borderLeftColor: "var(--or)", borderLeftWidth: "2px" },
  ".cm-searchMatch": { background: "color-mix(in srgb, var(--or) 22%, transparent)" },
  ".cm-panels": { background: "var(--soft)", color: "var(--ik)", borderTop: "1px solid var(--rl)" },
});

export default function CodeEditor({ text, onChange, label }: { text: string; onChange: (t: string) => void; label: string }) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const cb = useRef(onChange);
  cb.current = onChange;

  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: text,
        extensions: [
          lineNumbers(), highlightActiveLineGutter(), highlightActiveLine(), drawSelection(), history(),
          search(), highlightSelectionMatches(), EditorView.lineWrapping,
          markdown({ base: markdownLanguage }), syntaxHighlighting(style), theme,
          keymap.of([...defaultKeymap, ...historyKeymap, ...searchKeymap]),
          EditorView.contentAttributes.of({ "aria-label": label, spellcheck: "true" }),
          EditorView.updateListener.of((u) => { if (u.docChanged) cb.current(u.state.doc.toString()); }),
        ],
      }),
    });
    view.current = v;
    v.focus();
    return () => v.destroy();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // A change from outside (Discard, a restore) replaces the document.
  useEffect(() => {
    const v = view.current;
    if (v && v.state.doc.toString() !== text) v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text } });
  }, [text]);

  return <div className="cm-host" ref={host} />;
}

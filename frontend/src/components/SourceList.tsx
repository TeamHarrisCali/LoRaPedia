import { Fragment } from "react";

export interface Passage { title: string; text?: string; score?: number; section?: string }

const SHOWN_CHARS = 600;

/** Where an answer came from. Hover (or focus) a source to read the passage of the library it was drawn from. */
export function SourceList({ sources, chunks, focusable = false }: { sources: string[]; chunks: Passage[]; focusable?: boolean }) {
  return (
    <>
      {sources.map((title, i) => (
        <Fragment key={title}>
          {i > 0 && ", "}
          <Source title={title} passages={chunks.filter((c) => c.title === title && c.text)} focusable={focusable} />
        </Fragment>
      ))}
    </>
  );
}

function Source({ title, passages, focusable }: { title: string; passages: Passage[]; focusable: boolean }) {
  if (passages.length === 0) return <>{title}</>;  // an old row, or a demo one, with no passage kept
  return (
    <span className="group relative inline-block cursor-help underline decoration-dotted underline-offset-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-amber"
      tabIndex={focusable ? 0 : undefined}>
      {title}
      <span role="tooltip" className="invisible absolute left-0 top-full z-30 w-[min(30rem,85vw)] pt-1 opacity-0 transition group-hover:visible group-hover:opacity-100 group-focus:visible group-focus:opacity-100">
        <span className="block max-h-64 overflow-auto rounded-md border border-line bg-surface p-3 text-left text-xs font-normal normal-case leading-relaxed text-ink shadow-lg">
          <span className="mb-1 block font-semibold">{title}</span>
          {passages.map((p, i) => (
            <span key={i} className={`block ${i ? "mt-2 border-t border-line pt-2" : ""}`}>
              <span className="block text-muted">{[p.section, p.score !== undefined ? `score ${p.score}` : ""].filter(Boolean).join(" · ") || `passage ${i + 1}`}</span>
              <span className="block whitespace-pre-wrap">{p.text!.length > SHOWN_CHARS ? `${p.text!.slice(0, SHOWN_CHARS).trimEnd()}…` : p.text}</span>
            </span>
          ))}
        </span>
      </span>
    </span>
  );
}

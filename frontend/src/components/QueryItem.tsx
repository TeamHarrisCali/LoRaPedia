import { useState } from "react";
import { useCopy, useNodeMenu } from "../lib/nodeMenu";
import { clockTime, maxBytes } from "../lib/format";
import { partsOf } from "../lib/useQueries";
import type { QueryRow } from "../lib/types";
import { DeleteQuestion } from "./DeleteQuestion";
import { DeliveryBadge } from "./DeliveryBadge";
import { Icon } from "./icons";
import { SourceList } from "./SourceList";
import { Badge } from "./ui";

/** One question/answer exchange. With `expandable`, clicking reveals the passages used and the full prompt. */
export function QueryItem({ q, expandable = false, onDeleted }: { q: QueryRow; expandable?: boolean; onDeleted?: () => void }) {
  const [open, setOpen] = useState(false);
  const nodeMenu = useNodeMenu();
  const copy = useCopy();
  const parts = partsOf(q);
  const menu = (e: React.MouseEvent) => nodeMenu(e, { id: q.sender_id, name: q.sender_name }, { extra: [
    { label: "Copy the question", onSelect: () => void copy(q.question, "the question") },
    { label: "Copy the answer", onSelect: () => void copy(parts.join(" "), "the answer") },
  ] });
  const bytes = q.bytes ?? maxBytes(parts);
  const ts = q.ts ?? Date.now() / 1000;

  const flags = [q.debug?.fallback && "from the model's memory, unverified", q.debug?.mesh && "from the mesh data", q.debug?.demo && "demo data"].filter(Boolean) as string[];
  const body = (
    <>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-xs text-muted">
        <span className="font-mono tabular-nums">{clockTime(ts)}</span>
        <span className="font-semibold text-ink">{q.sender_name}</span>
        <span className="font-mono">{q.sender_id}</span>
        <span className="ml-auto flex items-center gap-3 font-mono tabular-nums">
          <span className={bytes > q.byte_limit ? "text-danger" : ""}>{bytes}/{q.byte_limit} B</span>
          {parts.length > 1 && <span>{parts.length} parts</span>}
          <span>{q.latency_s.toFixed(1)} s</span>
          <DeliveryBadge state={q.delivery?.state} parts={q.delivery?.parts} />
          {expandable && <Icon name="chevron" size={14} className={`transition ${open ? "rotate-90" : ""}`} />}
          {!expandable && <span className="-my-1.5 -mr-1.5"><DeleteQuestion id={q.id} compact onDeleted={onDeleted} /></span>}
        </span>
      </div>
      <p className="mt-1 text-sm"><span className="sr-only">Question: </span>{q.question}</p>
      <div className="mt-1 space-y-0.5">
        {parts.map((p, i) => (
          <p key={i} className="whitespace-pre-wrap break-words border-l-2 border-amber/60 pl-3 font-mono text-[13px] leading-relaxed">
            <span className="sr-only">{parts.length > 1 ? `Answer part ${i + 1}` : "Answer"}: </span>{p}
          </p>
        ))}
      </div>
      {(q.sources.length > 0 || flags.length > 0) && (
        <p className="mt-1 text-xs text-muted">
          {q.sources.length > 0 && <>from <SourceList sources={q.sources} chunks={q.debug.chunks} focusable={!expandable} /></>}
          {flags.map((f) => <span key={f} className="ml-2 text-amber-text">{f}</span>)}
        </p>
      )}
    </>
  );

  if (!expandable) return <li className="border-b border-line py-3" onContextMenu={menu}>{body}</li>;
  return (
    <li className="border-b border-line" onContextMenu={menu}>
      <button className="block w-full py-3 text-left hover:bg-raised/50" aria-expanded={open} onClick={() => setOpen(!open)}>{body}</button>
      {open && (
        <div className="space-y-4 border-t border-line py-4 text-sm">
          <div className="flex justify-end"><DeleteQuestion id={q.id} onDeleted={onDeleted} /></div>
          <div>
            <h3 className="mb-1 text-base font-semibold">Passages used</h3>
            {q.debug.chunks.length === 0 ? <p className="text-muted">Nothing relevant was found in the library.</p> : (
              <ol className="space-y-2">
                {q.debug.chunks.map((c, i) => (
                  <li key={i} className="rounded-md border border-line bg-bg p-3">
                    <p className="mb-1 flex justify-between"><span className="font-semibold">{i + 1}. {c.title}</span><span className="font-mono text-xs text-muted">score {c.score}</span></p>
                    <p className="text-muted">{c.text}</p>
                  </li>
                ))}
              </ol>
            )}
          </div>
          <div>
            <h3 className="mb-1 text-base font-semibold">Full prompt {q.debug.compressed && <Badge tone="amber">compressed once</Badge>}</h3>
            <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md border border-line bg-bg p-3 font-mono text-xs">{q.debug.prompt}</pre>
          </div>
        </div>
      )}
    </li>
  );
}

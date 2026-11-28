import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorText } from "../lib/api";
import { readManifest, uploadBundle } from "../lib/bundle";
import { fmtBytes } from "../lib/format";
import { useSettings } from "../lib/settings";
import { useToast } from "../lib/toast";
import type { BundleManifest, ExportPlan, ImportStatus, IndexProgress, KbStats, Zim } from "../lib/types";
import { usePoll } from "../lib/usePoll";
import { Badge, Button, Card, Progress, SectionTitle } from "./ui";

const ACTIVE = ["receiving", "checking", "installing", "indexing"];
const PHASE: Record<string, string> = {
  receiving: "Receiving the bundle", checking: "Checking the files", installing: "Putting the Wikipedia files in place",
  indexing: "Adding to the search index (a few minutes for a big one)",
};

/** Knowledge → Export and import: carry Wikipedia files and the work already done indexing them to another computer, or keep a copy. */
export function LibraryTransfer({ onChanged }: { onChanged?: () => void }) {
  const plan = usePoll(() => api.get<ExportPlan>("/api/kb/export/plan"), 15000);
  const progress = usePoll(() => api.get<IndexProgress>("/api/kb/index/status"), 3000);
  const indexing = progress.data?.state === "running" || progress.data?.state === "paused";
  return (
    <>
      {indexing && <p role="status" className="mb-4 rounded-lg border border-amber/60 p-3 text-sm">Indexing is in progress. Exporting and importing wait until it has finished or been stopped (Indexing tab), because the index is being written.</p>}
      <ExportCard plan={plan.data} blocked={indexing} />
      <ImportCard plan={plan.data} blocked={indexing} onChanged={() => { void plan.reload(); onChanged?.(); }} />
    </>
  );
}

function ExportCard({ plan, blocked }: { plan: ExportPlan | null; blocked: boolean }) {
  const [unticked, setUnticked] = useState<Set<string>>(new Set());   // what the user switched off: anything new (just imported, just downloaded) starts ticked
  const [withIndex, setWithIndex] = useState(true);
  const [preparing, setPreparing] = useState(false);
  useEffect(() => { if (!preparing) return; const t = setTimeout(() => setPreparing(false), 90000); return () => clearTimeout(t); }, [preparing]);

  const items = plan?.items ?? [];
  const chosen = items.filter((i) => i.available && !unticked.has(i.name));
  const files = chosen.reduce((n, i) => n + i.zim_bytes, 0);
  const chunks = withIndex ? chosen.reduce((n, i) => n + i.indexed_chunks, 0) : 0;
  const indexBytes = plan && plan.total_chunks > 0 ? Math.round(plan.index_bytes * (chunks / plan.total_chunks)) : 0;
  const tight = plan !== null && indexBytes > 0 && plan.free_bytes < indexBytes * 1.25 + (50 << 20);
  const url = `/api/kb/export?${chosen.map((i) => `names=${encodeURIComponent(i.name)}`).join("&")}&with_index=${withIndex}`;
  const toggle = (name: string) => setUnticked((p) => { const n = new Set(p); if (n.has(name)) n.delete(name); else n.add(name); return n; });

  return (
    <Card className="mb-5">
      <SectionTitle hint="One .tar file with the Wikipedia files you choose and, if you like, the search index already built for them, so the other computer does not have to download and index again.">Export</SectionTitle>
      {plan && items.length === 0 ? <p className="text-sm text-muted">The library is empty. Add or download a Wikipedia file first (Library tab).</p> : (
        <>
          <ul className="mb-3 space-y-1.5">
            {items.map((i) => (
              <li key={i.name}>
                <label className={`flex items-start gap-3 rounded-lg border border-line px-3 py-2 text-sm ${i.available ? "cursor-pointer hover:border-muted" : "opacity-60"}`}>
                  <input type="checkbox" className="mt-1" disabled={!i.available} checked={i.available && !unticked.has(i.name)} onChange={() => toggle(i.name)} />
                  <span className="min-w-0 flex-1">
                    <span className="font-medium">{i.title}</span> <span className="font-mono text-xs text-muted">{i.name}</span>
                    <span className="block text-xs text-muted">
                      {i.available ? `${fmtBytes(i.zim_bytes)}` : `cannot be exported: ${i.problem}`}
                      {i.available && (i.indexed_chunks > 0 ? ` · indexed (${i.indexed_chunks.toLocaleString()} passages)` : " · not indexed")}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <label className="mb-3 flex cursor-pointer items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1" checked={withIndex} onChange={(e) => setWithIndex(e.target.checked)} />
            <span><span className="font-medium">Include the search index</span><span className="block text-xs text-muted">Hours of work saved on the other end. It only works there with the same search model ({plan?.embedder ?? "none yet"}). Without it the Wikipedia files arrive unindexed.</span></span>
          </label>
          <p className="mb-3 text-sm" role="status">
            {chosen.length === 0 ? <span className="text-muted">Choose at least one file.</span> : <>About <b>{fmtBytes(files + indexBytes)}</b> to download ({fmtBytes(files)} of Wikipedia{indexBytes > 0 ? `, about ${fmtBytes(indexBytes)} of index` : ""}).</>}
          </p>
          {tight && <p role="alert" className="mb-3 text-sm text-danger">Building the index part needs about {fmtBytes(indexBytes * 1.25)} of free space for a moment, and only {fmtBytes(plan!.free_bytes)} is free here.</p>}
          <div className="flex flex-wrap items-center gap-3">
            {blocked || chosen.length === 0 || tight
              ? <Button variant="primary" icon="download" disabled>Download bundle</Button>
              : <a href={url} download onClick={() => setPreparing(true)} className="inline-flex items-center justify-center gap-2 rounded-lg bg-amber px-3.5 py-2 text-sm font-semibold text-amber-on transition hover:brightness-110">Download bundle</a>}
            {preparing && <span className="text-sm text-muted" role="status">Preparing it. With an index this can take a minute before your browser starts saving.</span>}
          </div>
        </>
      )}
    </Card>
  );
}

function ImportCard({ plan, blocked, onChanged }: { plan: ExportPlan | null; blocked: boolean; onChanged: () => void }) {
  const toast = useToast();
  const { settings } = useSettings();
  const lib = usePoll(() => api.get<Zim[]>("/api/kb/library"), 8000);
  const stats = usePoll(() => api.get<KbStats>("/api/kb/stats"), 8000);
  const [file, setFile] = useState<File | null>(null);
  const [manifest, setManifest] = useState<BundleManifest | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [replace, setReplace] = useState(false);
  const [sent, setSent] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [watching, setWatching] = useState(false);
  const abort = useRef<(() => void) | null>(null);
  const status = usePoll(() => api.get<ImportStatus>("/api/kb/import/status"), 1000, watching);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { api.get<ImportStatus>("/api/kb/import/status").then((s) => { if (ACTIVE.includes(s.phase)) setWatching(true); }).catch(() => {}); }, []);
  const st = status.data;
  const running = !!st && ACTIVE.includes(st.phase);
  useEffect(() => {
    if (!st || !watching) return;
    if (st.phase === "done") { setWatching(false); toast.success("Library imported."); onChanged(); }
    else if (st.phase === "error") setWatching(false);
  }, [st?.phase]); // eslint-disable-line react-hooks/exhaustive-deps

  async function choose(f: File | null) {
    setFile(f); setManifest(null); setProblem(null); setReplace(false);
    if (!f) return;
    try { setManifest(await readManifest(f)); } catch (e) { setProblem(errorText(e)); }
  }

  const libNames = new Set((lib.data ?? []).map((z) => z.name));
  const clash = manifest ? manifest.items.filter((i) => libNames.has(i.name)).map((i) => i.name) : [];
  const keepChunks = (lib.data ?? []).filter((z) => !(replace && clash.includes(z.name))).reduce((n, z) => n + z.indexed_chunks, 0);
  const wrongModel = !!manifest?.embedder && !!stats.data?.embedder && stats.data.embedder !== manifest.embedder && keepChunks > 0;
  const nodeModel = settings ? (settings.embed_backend === "hash" ? "hash-384" : `ollama:${settings.embed_model}`) : null;
  const need = manifest ? manifest.items.reduce((n, i) => n + i.zim_bytes, 0) + 2 * manifest.index_bytes + (64 << 20) : 0;
  const noSpace = !!plan && need > plan.free_bytes;
  const canStart = !!manifest && !uploading && !running && !blocked && !wrongModel && !noSpace && (clash.length === 0 || replace);

  async function start() {
    if (!file) return;
    setSent(0); setUploading(true);
    const up = uploadBundle(`/api/kb/import?replace=${replace}`, file, setSent);
    abort.current = up.abort;
    try {
      const r = await up.done;
      if (r.status >= 400) { setProblem(typeof (r.body as { detail?: string } | null)?.detail === "string" ? (r.body as { detail: string }).detail : `The server refused the bundle (${r.status}).`); }
      else { setWatching(true); void status.reload(); }
    } catch (e) { setProblem(errorText(e)); } finally { setUploading(false); abort.current = null; }
  }

  const finished = st?.phase === "done" ? st : null;
  const failed = st?.phase === "error" ? st : null;
  const pct = file && file.size ? Math.min(100, (sent / file.size) * 100) : 0;
  return (
    <Card className="mb-5">
      <SectionTitle hint="Add the contents of a bundle made by Export (on this or another computer). Keep this page open until it says it is done.">Import</SectionTitle>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <input ref={input} type="file" accept=".tar,application/x-tar" className="sr-only" id="bundle-file" disabled={uploading || running} onChange={(e) => void choose(e.target.files?.[0] ?? null)} />
        <label htmlFor="bundle-file" className={`inline-flex items-center gap-2 rounded-lg border border-line bg-raised px-3.5 py-2 text-sm ${uploading || running ? "opacity-50" : "cursor-pointer hover:border-muted"}`}>Choose a bundle…</label>
        {file && <span className="text-sm text-muted">{file.name} · {fmtBytes(file.size)}</span>}
      </div>

      {problem && <p role="alert" className="mb-3 rounded-lg border border-danger/60 p-3 text-sm text-danger">{problem}</p>}

      {manifest && (
        <div className="mb-3 rounded-lg border border-line bg-bg p-3 text-sm">
          <p className="mb-2 text-muted">Made {new Date(manifest.created * 1000).toLocaleString()} by LoRaPedia {manifest.app_version}.</p>
          <ul className="space-y-1">
            {manifest.items.map((i) => (
              <li key={i.name} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-medium">{i.title}</span><span className="font-mono text-xs text-muted">{i.name}</span>
                <span className="text-xs text-muted">{fmtBytes(i.zim_bytes)}{i.index ? ` · ${i.index.chunks.toLocaleString()} passages indexed${i.index.status && i.index.status !== "done" ? ` (${i.index.status})` : ""}` : " · no index"}</span>
                {clash.includes(i.name) && <Badge tone="amber">already here</Badge>}
              </li>
            ))}
          </ul>
          {manifest.embedder && <p className="mt-2 text-xs text-muted">Index built with the search model <span className="font-mono">{manifest.embedder}</span>.</p>}
          {manifest.embedder && nodeModel && manifest.embedder !== nodeModel && !wrongModel && (
            <p className="mt-2 text-xs text-amber-text">This computer is set to search with <span className="font-mono">{nodeModel}</span>. After importing, choose <span className="font-mono">{manifest.embedder}</span> on the <Link className="underline" to="/model">Model</Link> page (Embedding model), or searches will not use the imported index.</p>
          )}
        </div>
      )}

      {manifest && clash.length > 0 && (
        <label className="mb-3 flex cursor-pointer items-start gap-3 text-sm">
          <input type="checkbox" className="mt-1" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
          <span><span className="font-medium">Replace what is already here</span><span className="block text-xs text-muted">{clash.join(", ")} will be overwritten by the bundle's copy (its index is replaced too). This cannot be undone.</span></span>
        </label>
      )}
      {wrongModel && <p role="alert" className="mb-3 text-sm text-danger">This computer's search index was built with <span className="font-mono">{stats.data?.embedder}</span> and the bundle's with <span className="font-mono">{manifest?.embedder}</span>; one index cannot hold both. Remove the other library entries first (Library tab), or export the bundle again from a node that uses <span className="font-mono">{stats.data?.embedder}</span>.</p>}
      {noSpace && <p role="alert" className="mb-3 text-sm text-danger">Not enough free disk space: this import needs about {fmtBytes(need)} (the files, plus the index twice while it is merged) and {fmtBytes(plan!.free_bytes)} is free.</p>}

      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" icon="upload" disabled={!canStart} onClick={() => void start()}>Import</Button>
        {uploading && <Button onClick={() => abort.current?.()}>Cancel</Button>}
      </div>

      {uploading && (
        <div className="mt-4" role="status">
          <Progress value={pct} label="Upload progress" />
          <p className="mt-1 font-mono text-xs text-muted">Sending {fmtBytes(sent)} of {fmtBytes(file?.size ?? 0)} ({pct.toFixed(0)}%)</p>
        </div>
      )}
      {!uploading && running && st && (
        <div className="mt-4" role="status">
          <p className="mb-1 flex items-center gap-2 text-sm"><Badge tone="amber">{st.phase}</Badge>{PHASE[st.phase] ?? st.message}</p>
          {st.phase === "receiving" && st.total ? <><Progress value={((st.received ?? 0) / st.total) * 100} label="Received" /><p className="mt-1 font-mono text-xs text-muted">{fmtBytes(st.received ?? 0)} of {fmtBytes(st.total)}</p></> : <Progress value={100} label="Working" />}
        </div>
      )}
      {failed && <p role="alert" className="mt-4 rounded-lg border border-danger/60 p-3 text-sm text-danger">Import failed: {failed.error} Nothing was added.</p>}
      {finished?.result && (
        <div className="mt-4 rounded-lg border border-teal/50 p-3 text-sm" role="status">
          <p className="font-medium text-teal">Imported.</p>
          <p className="text-muted">
            {finished.result.added.length > 0 && <>Added {finished.result.added.join(", ")}. </>}
            {finished.result.replaced.length > 0 && <>Replaced {finished.result.replaced.join(", ")}. </>}
            {Object.values(finished.result.chunks).reduce((a, b) => a + b, 0) > 0 && <>{Object.values(finished.result.chunks).reduce((a, b) => a + b, 0).toLocaleString()} passages are searchable. </>}
          </p>
          {finished.result.matches_settings === false && (
            <p className="mt-1 text-amber-text">This computer is set to search with <span className="font-mono">{finished.result.node_embedder}</span>, but the index was built with <span className="font-mono">{finished.result.embedder}</span>. Switch the embedding model on the <Link className="underline" to="/model">Model</Link> page so searches use it.</p>
          )}
        </div>
      )}
    </Card>
  );
}

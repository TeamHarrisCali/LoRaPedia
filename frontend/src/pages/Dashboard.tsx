import { useState } from "react";
import { Link } from "react-router-dom";
import { ClearHistory } from "../components/ClearHistory";
import { QueryItem } from "../components/QueryItem";
import { Sparkline } from "../components/Sparkline";
import { SignalGlyph } from "../components/SignalGlyph";
import { Button, Card, EmptyState, PageHeader, Readout, SectionTitle } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useSettings } from "../lib/settings";
import { useToast } from "../lib/toast";
import type { Health, KbStats, MeshNodes, RadioStatus, WizardState } from "../lib/types";
import { useTestQuestion } from "../lib/useTestQuestion";
import { useQueries } from "../lib/useQueries";
import { usePoll } from "../lib/usePoll";

export function Dashboard() {
  const toast = useToast();
  const { settings } = useSettings();
  const health = usePoll(() => api.get<Health>("/api/health"), 3000);
  const radio = usePoll(() => api.get<RadioStatus>("/api/radio/status"), 5000);
  const llm = usePoll(() => api.get<{ ok: boolean; detail: string }>("/api/llm/status"), 10000);
  const mesh = usePoll(() => api.get<MeshNodes>("/api/mesh/nodes"), 15000);
  const kb = usePoll(() => api.get<KbStats>("/api/kb/stats"), 10000);
  const act = usePoll(() => api.get<{ hours: number[]; queries: number; avg_latency_s: number }>("/api/stats/activity"), 15000);
  const wizard = usePoll(() => api.get<WizardState>("/api/wizard"), 20000);
  const { queries, loaded, reload } = useQueries(5);

  const [text, setText] = useState("");
  const { ask, sending, answer, note } = useTestQuestion(() => void act.reload());

  async function seed() {
    try { await api.post("/api/demo/seed"); toast.success("Added demo conversations."); void reload(); void act.reload(); }
    catch (e) { toast.error(errorText(e)); }
  }

  const h = health.data, r = radio.data;
  const unreachable = !!health.error && !h; // only after a request actually failed, not while loading
  return (
    <>
      <PageHeader title="Dashboard" subtitle={unreachable ? "Cannot reach the LoRaPedia server. Is it running?" : h ? (r?.active === "simulator" ? "Online, no radio attached (simulator)." : "Online.") : "Connecting…"} />

      {wizard.data && !wizard.data.finished && (
        <Card variant="panel" className="mb-5 flex flex-wrap items-center justify-between gap-3 border-amber/50">
          <p className="text-sm"><b className="font-semibold">Setup is not finished.</b> <span className="text-muted">{wizard.data.done.length} of 6 steps done.</span></p>
          <Link to="/setup" className="rounded-md bg-amber px-3 py-1.5 text-sm font-semibold text-amber-on">Continue setup</Link>
        </Card>
      )}

      <Readout items={[
        { label: "Radio", to: "/radio", value: r?.active === "meshtastic" ? (r.device.short_name ?? r.node_id) : "simulator",
          note: r?.active === "meshtastic" ? <span className="inline-flex items-center gap-1.5"><SignalGlyph snr={r.snr} />{r.rssi != null ? `${r.rssi} dBm` : "waiting for packets"}</span> : (r?.error ?? "no device") },
        { label: "Mesh", to: "/nodes", value: mesh.data ? `${mesh.data.summary.nodes_total} node${mesh.data.summary.nodes_total === 1 ? "" : "s"}` : "–",
          note: mesh.data ? (mesh.data.summary.nodes_total === 0 ? "none heard yet" : `${mesh.data.summary.heard_1h} heard in the last hour`) : undefined },
        { label: "Model", to: "/model", value: settings?.llm_backend === "mock" ? "demo mode" : (settings?.llm_model ?? "–"), note: llm.data ? (llm.data.ok ? "ready" : llm.data.detail) : undefined },
        { label: "Knowledge", to: "/knowledge", value: kb.data && kb.data.articles > 0 ? `${kb.data.articles.toLocaleString()} articles` : "demo data", note: kb.data && kb.data.articles > 0 ? undefined : "add a Wikipedia file" },
        { label: "Today", to: "/feed", value: `${act.data?.queries ?? 0} question${act.data?.queries === 1 ? "" : "s"}`, note: `${(act.data?.avg_latency_s ?? 0).toFixed(1)} s average` },
      ]} />

      <Card className="mb-5">
        <SectionTitle>Questions per hour, last 24 h</SectionTitle>
        <Sparkline data={act.data?.hours ?? new Array(24).fill(0)} label={`Questions per hour over the last 24 hours, ${act.data?.hours.reduce((a, b) => a + b, 0) ?? 0} in total`} />
        <div className="mt-1 flex justify-between text-xs text-muted"><span>24h ago</span><span>now</span></div>
      </Card>

      <Card className="mb-5">
        <SectionTitle hint="Goes through the whole pipeline as a made-up node. Nothing is sent over the air.">Try a question</SectionTitle>
        <form onSubmit={(e) => { e.preventDefault(); void ask(text); }} className="flex flex-wrap gap-2">
          <label className="sr-only" htmlFor="test-q">Test question</label>
          <input id="test-q" className="field min-w-56 flex-1" placeholder="e.g. what is a quasar?" value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" busy={sending}>Ask</Button>
        </form>
        {note && <p className="mt-3 text-sm text-amber-text" role="status">{note}</p>}
        {sending && <p className="mt-3 text-sm text-muted" role="status">Waiting for the model (the first answer after a start is slow).</p>}
        {answer && <ul className="mt-4"><QueryItem q={answer} /></ul>}
      </Card>

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-sans text-base font-semibold tracking-normal">Recent</h2>
        {queries.length > 0 && <ClearHistory onCleared={() => { void reload(); void act.reload(); }} />}
      </div>
      {loaded && queries.length === 0 ? (
        <EmptyState title="No questions yet">
          <p>Ask one above, or load some sample conversations to see how the dashboard looks.</p>
          <Button className="mt-3" onClick={seed}>Load demo data</Button>
        </EmptyState>
      ) : <ul className="space-y-3">{queries.map((q) => <QueryItem key={q.id} q={q} onDeleted={() => { void reload(); void act.reload(); }} />)}</ul>}
    </>
  );
}

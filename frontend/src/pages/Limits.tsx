import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useNodeMenu } from "../lib/nodeMenu";
import { NodePicker } from "../components/NodePicker";
import { Pager } from "../components/Pager";
import { SaveBar } from "../components/SaveBar";
import { TabPanel, Tabs, rememberTab, rememberedTab } from "../components/Tabs";
import { Badge, Button, Card, Field, PageHeader, SectionTitle, Toggle } from "../components/ui";
import { api, errorText } from "../lib/api";
import { timeAgo } from "../lib/format";
import { useDraft, useSettings } from "../lib/settings";
import { useToast } from "../lib/toast";
import type { LimitNode, LimitsData } from "../lib/types";
import { usePaged } from "../lib/usePaged";
import { usePoll } from "../lib/usePoll";

const TABS = [{ id: "all", label: "Everyone" }, { id: "today", label: "Asked today" }, { id: "timeout", label: "On timeout" }, { id: "blocked", label: "Blocked" }, { id: "allowed", label: "Allowed" }, { id: "own", label: "Own limit" }];
const NODE_ID = /^![0-9a-f]{8}$/;

export function Limits() {
  const toast = useToast();
  const { reload } = useSettings();
  const { draft, set, dirty, save, discard } = useDraft();
  const data = usePoll(() => api.get<LimitsData>("/api/limits"), 15000);
  const [tab, setTab] = useState(() => rememberedTab("limits", "all", TABS.map((t) => t.id)));
  const [params] = useSearchParams();
  const nodeMenu = useNodeMenu();
  const [q, setQ] = useState(() => params.get("node") ?? "");  // "Limits for this node" from a right-click menu
  const [extra, setExtra] = useState<string[]>([]);
  const [adding, setAdding] = useState("");

  const nodes = useMemo<LimitNode[]>(() => {
    const have = new Set(data.data?.nodes.map((n) => n.id));
    const blank = (id: string): LimitNode => ({ id, name: id, last_heard: null, asked_today: 0, asked_total: 0, last_asked: null, custom_cap: null, cap: 0, blocked: false, allowed: false, strikes: 0, timeout_left: null });
    return [...extra.filter((id) => !have.has(id)).map(blank), ...(data.data?.nodes ?? [])].map((n) => ({
      ...n, blocked: draft ? draft.blocklist.includes(n.id) : n.blocked, allowed: draft ? draft.allowlist.includes(n.id) : n.allowed,
      custom_cap: draft ? (draft.node_daily_limits[n.id] ?? null) : n.custom_cap,
    }));
  }, [data.data, extra, draft]);

  const counts: Record<string, number> = useMemo(() => ({
    all: nodes.length, today: nodes.filter((n) => n.asked_today > 0).length, timeout: nodes.filter((n) => n.timeout_left !== null).length, blocked: nodes.filter((n) => n.blocked).length,
    allowed: nodes.filter((n) => n.allowed).length, own: nodes.filter((n) => n.custom_cap !== null).length,
  }), [nodes]);

  const shown = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const keep: Record<string, (n: LimitNode) => boolean> = { all: () => true, today: (n) => n.asked_today > 0, timeout: (n) => n.timeout_left !== null, blocked: (n) => n.blocked, allowed: (n) => n.allowed, own: (n) => n.custom_cap !== null };
    return nodes.filter((n) => keep[tab](n) && words.every((w) => `${n.name} ${n.id}`.toLowerCase().includes(w)));
  }, [nodes, tab, q]);
  const paged = usePaged(shown, 12, `${tab}|${q}`);
  if (!draft) return <p className="text-muted" role="status">Loading…</p>;

  const defaultCap = draft.daily_limit_default;
  const flip = (list: string[], id: string, on: boolean) => (on ? [...list.filter((x) => x !== id), id] : list.filter((x) => x !== id));
  const setOwn = (id: string, raw: string) => {
    const next = { ...draft.node_daily_limits };
    if (raw.trim() === "") delete next[id]; else next[id] = Math.max(0, Math.min(1000, Math.round(Number(raw)) || 0));
    set({ node_daily_limits: next });
  };
  async function liftTimeout(id: string) {
    try { await api.del(`/api/limits/timeouts/${encodeURIComponent(id)}`); toast.success("Timeout lifted."); await data.reload(); } catch (e) { toast.error(errorText(e)); }
  }
  async function saveAll() { if (await save()) { await reload(); await data.reload(); toast.success("Limits saved."); } }
  function add() { if (NODE_ID.test(adding)) { setExtra((e) => [...new Set([adding, ...e])]); setTab("all"); setQ(adding); setAdding(""); } }

  return (
    <>
      <PageHeader title="Limits" subtitle="Who may ask, and how often: block a node, allow only some, or set a daily limit." />

      <Card className="mb-5">
        <SectionTitle hint="Beyond the rate limit in Settings. A node over its limit is told once, then ignored until midnight. Commands never count.">Daily limit</SectionTitle>
        <div className="max-w-xs">
          <Field label="Questions per node per day" htmlFor="lim-default" help="0 means no limit. Each node can have its own number below.">
            <input id="lim-default" type="number" min={0} max={1000} className="field" value={defaultCap} onChange={(e) => set({ daily_limit_default: Math.max(0, Math.min(1000, Math.round(Number(e.target.value)) || 0)) })} />
          </Field>
        </div>
        {draft.allowlist.length > 0 && <p className="text-sm text-amber-text" role="status">Only the {draft.allowlist.length} allowed node{draft.allowlist.length === 1 ? "" : "s"} below are answered; everyone else is ignored. Turn every “Allow” off to answer everyone again.</p>}
      </Card>

      <Card className="mb-5">
        <SectionTitle hint="A message that arrives before its sender's timer (the rate limit in Settings) has run out counts as probable spam. The first gets a &quot;Slow down&quot;; enough of them put the sender on a timeout.">Spam guard</SectionTitle>
        <Toggle checked={draft.spam_guard} onChange={(v) => set({ spam_guard: v })} label="Put senders who flood the node on a timeout" />
        {draft.spam_guard && (
          <>
            <div className="grid gap-x-6 sm:grid-cols-3">
              <Field label="Probable-spam messages before a timeout" htmlFor="sg-n"><input id="sg-n" type="number" min={2} max={50} className="field" value={draft.spam_strikes} onChange={(e) => set({ spam_strikes: Math.max(2, Math.min(50, Math.round(Number(e.target.value)) || 5)) })} /></Field>
              <Field label="…within this many seconds" htmlFor="sg-w"><input id="sg-w" type="number" min={10} max={3600} className="field" value={draft.spam_window_s} onChange={(e) => set({ spam_window_s: Math.max(10, Math.min(3600, Math.round(Number(e.target.value)) || 60)) })} /></Field>
              <Field label="Timeout length (minutes)" htmlFor="sg-m" help="Then: one notice, and no answers, not even to ?ping, until it ends."><input id="sg-m" type="number" min={1} max={1440} className="field" value={draft.spam_timeout_min} onChange={(e) => set({ spam_timeout_min: Math.max(1, Math.min(1440, Math.round(Number(e.target.value)) || 10)) })} /></Field>
            </div>
            <Toggle checked={draft.spam_warn} onChange={(v) => set({ spam_warn: v })} label='Say "Slow down" on the first one' />
            <Toggle checked={draft.spam_lift_notice} onChange={(v) => set({ spam_lift_notice: v })} label="Tell the sender when the timeout is over" help="One direct message when the time runs out (or when you lift it here). Until then every question and command from that node is dropped." />
          </>
        )}
      </Card>

      <Card className="mb-5">
        <SectionTitle hint="Everyone heard or who has asked. If any node is allowed, only allowed nodes are answered.">Nodes</SectionTitle>
        <Tabs label="Which nodes" active={tab} onChange={(id) => { setTab(id); rememberTab("limits", id); }}
          tabs={TABS.map((t) => ({ ...t, badge: <Badge>{counts[t.id]}</Badge> }))} />
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <input aria-label="Search nodes" type="search" className="field max-w-xs" placeholder="Search name or id…" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-full sm:w-64"><NodePicker id="lim-add" label="Add a node by id" allowId value={adding} onChange={setAdding} placeholder="Add a node: type an id…"
              nodes={nodes.map((n) => ({ id: n.id, label: n.name, detail: n.id }))} /></div>
            <Button disabled={!NODE_ID.test(adding)} onClick={add}>Add</Button>
          </div>
        </div>
        {TABS.map((t) => (
          <TabPanel key={t.id} id={t.id} active={tab}>
            {shown.length === 0 ? <p className="text-sm text-muted">{q ? "No node matches." : t.id === "all" ? "No nodes yet." : "None."}</p> : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <caption className="sr-only">Nodes, today's questions and limits</caption>
                  <thead className="text-xs uppercase tracking-wide text-muted"><tr>
                    <th className="py-2 pr-3 font-medium">Node</th><th className="pr-3 font-medium">Today</th><th className="pr-3 font-medium">Own limit</th><th className="pr-3 font-medium">Block</th><th className="font-medium">Allow</th>
                  </tr></thead>
                  <tbody>
                    {paged.slice.map((n) => {
                      const cap = n.custom_cap ?? defaultCap;
                      const full = cap > 0 && n.asked_today >= cap;
                      return (
                        <tr key={n.id} className="border-t border-line align-middle" onContextMenu={(e) => nodeMenu(e, { id: n.id, name: n.name }, {
                          onBlock: (block) => set({ blocklist: flip(draft.blocklist, n.id, block) }),
                          extra: [
                            { label: n.allowed ? "Stop allowing this node (then Save)" : "Allow this node (then Save)", onSelect: () => set({ allowlist: flip(draft.allowlist, n.id, !n.allowed) }) },
                            ...(n.timeout_left !== null ? [{ label: "Lift the timeout", onSelect: () => void liftTimeout(n.id) }] : []),
                          ] })}>
                          <td className="py-2 pr-3"><span className="font-medium">{n.name}</span>{n.timeout_left !== null && <span className="block text-xs text-amber-text">On timeout, {Math.floor(n.timeout_left / 60)}:{String(n.timeout_left % 60).padStart(2, "0")} left <button type="button" className="ml-1 underline" onClick={() => void liftTimeout(n.id)}>Lift it</button></span>}{n.timeout_left === null && n.strikes > 0 && <span className="block text-xs text-amber-text">{n.strikes} probable spam message{n.strikes === 1 ? "" : "s"} just now</span>}<span className="block font-mono text-xs text-muted">{n.id}{n.last_asked ? ` · asked ${timeAgo(n.last_asked)}` : n.last_heard ? ` · heard ${timeAgo(n.last_heard)}` : ""}</span></td>
                          <td className="pr-3"><span className={full ? "font-semibold text-amber-text" : ""}>{n.asked_today}{cap > 0 ? ` of ${cap}` : ""}</span>{full && <> <Badge tone="amber">limit reached</Badge></>}<span className="block text-xs text-muted">{n.asked_total} in all</span></td>
                          <td className="pr-3"><input aria-label={`Own daily limit for ${n.name}`} type="number" min={0} max={1000} className="field w-24" placeholder={defaultCap > 0 ? String(defaultCap) : "none"} value={n.custom_cap ?? ""} onChange={(e) => setOwn(n.id, e.target.value)} /></td>
                          <td className="pr-3"><input type="checkbox" role="switch" aria-label={`Block ${n.name}`} className="h-5 w-5" checked={n.blocked} onChange={(e) => set({ blocklist: flip(draft.blocklist, n.id, e.target.checked) })} /></td>
                          <td><input type="checkbox" role="switch" aria-label={`Allow ${n.name}`} className="h-5 w-5" checked={n.allowed} onChange={(e) => set({ allowlist: flip(draft.allowlist, n.id, e.target.checked) })} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </TabPanel>
        ))}
        <Pager page={paged.page} pages={paged.pages} total={paged.total} size={paged.size} onPage={paged.setPage} noun="nodes" />
        <p className="mt-3 text-sm text-muted">The own-limit box is empty when a node uses the daily limit above; 0 means no limit for that node. Changes apply when you save.</p>
      </Card>
      <SaveBar dirty={dirty} onSave={() => void saveAll()} onDiscard={discard} />
    </>
  );
}

/** Every page, grouped the way people think about them. The sidebar, the phone menu, the page headings and the "Go to" search all read this one list. */
export interface NavItem { to: string; label: string; icon: string; hint: string; keywords?: string; end?: boolean }
export interface NavGroup { id: string; title?: string; items: NavItem[] }

export const NAV_GROUPS: NavGroup[] = [
  { id: "overview", items: [
    { to: "/", label: "Dashboard", icon: "dashboard", end: true, hint: "How the node is doing, and a place to try a question", keywords: "home status overview test ask" },
    { to: "/feed", label: "Live Feed", icon: "feed", hint: "Questions and answers as they happen", keywords: "questions answers log history delivery messages queries" },
  ] },
  { id: "mesh", title: "Mesh", items: [
    { to: "/nodes", label: "Nodes", icon: "nodes", hint: "Every node the radio has heard", keywords: "devices neighbours battery hops name note label" },
    { to: "/map", label: "Map", icon: "map", hint: "Where the nodes are", keywords: "position location gps street openstreetmap tiles" },
    { to: "/messages", label: "Messages", icon: "send", hint: "Write to a node yourself", keywords: "dm direct chat send text public post" },
    { to: "/traceroute", label: "Traceroute", icon: "route", hint: "Which way a packet goes to a node", keywords: "path hops route trace" },
  ] },
  { id: "insights", title: "Insights", items: [
    { to: "/links", label: "Link quality", icon: "link", hint: "How well each neighbour is heard", keywords: "signal snr rssi range distance direct" },
    { to: "/telemetry", label: "Telemetry", icon: "chart", hint: "Battery, temperature and other sensor readings", keywords: "sensors battery voltage temperature humidity pressure csv export" },
    { to: "/trends", label: "Trends", icon: "trend", hint: "When the mesh is busiest", keywords: "busy hours packets heat map relays" },
  ] },
  { id: "answers", title: "Answers", items: [
    { to: "/knowledge", label: "Knowledge", icon: "book", hint: "Wikipedia and other libraries LoRaPedia answers from", keywords: "wikipedia zim index library articles download" },
    { to: "/model", label: "Model", icon: "cpu", hint: "The language model that writes answers", keywords: "llm ollama ai install gpu" },
    { to: "/limits", label: "Limits", icon: "shield", hint: "Who may ask, and how much", keywords: "block allow daily limit rate allowlist blocklist" },
  ] },
  { id: "radio", title: "Radio", items: [
    { to: "/radio", label: "Connection", icon: "radio", end: true, hint: "Connect the Meshtastic radio", keywords: "usb serial wifi bluetooth device port connect" },
    { to: "/radio/settings", label: "Radio settings", icon: "sliders", hint: "Region, role, name and position stored on the radio", keywords: "region lora preset hop name fixed position channel config" },
  ] },
];

/** Settings and the setup guide sit apart at the bottom: they are about LoRaPedia itself, not about the mesh. */
export const NAV_FOOT: NavItem[] = [
  { to: "/settings", label: "Settings", icon: "settings", hint: "Everything adjustable, in tabs", keywords: "options preferences units temperature theme backup update channel retention street map" },
  { to: "/setup", label: "Setup guide", icon: "wand", hint: "The first-run steps, any time", keywords: "wizard first run install getting started" },
];

export const ALL_NAV: (NavItem & { group?: string })[] = [
  ...NAV_GROUPS.flatMap((g) => g.items.map((i) => ({ ...i, group: g.title }))),
  ...NAV_FOOT,
];

/** The top navbar's sections: the groups above, plus Settings (and the setup guide) on the right. The sidebar lists the pages of the current section only. */
export interface Section { id: string; title: string; items: NavItem[] }
export const SECTIONS: Section[] = [
  ...NAV_GROUPS.map((g) => ({ id: g.id, title: g.title ?? "Overview", items: g.items })),
  { id: "settings", title: "Settings", items: NAV_FOOT },
];

/** The section a path belongs to (the page it is on decides it, so the sidebar follows the address, not a click). */
export function sectionOf(path: string): Section | undefined {
  const page = pageOf(path);
  return page ? SECTIONS.find((s) => s.items.some((i) => i.to === page.to)) : undefined;
}

/** Where a click on a section's tab goes: the page last visited in it (this browser tab), else its first page. */
export function sectionTarget(s: Section): string {
  try { const last = sessionStorage.getItem(`lp-last:${s.id}`); if (last && s.items.some((i) => i.to === last)) return last; } catch { /* private window: the first page */ }
  return s.items[0].to;
}
export function rememberPage(s: Section, to: string): void {
  try { sessionStorage.setItem(`lp-last:${s.id}`, to); } catch { /* not remembered */ }
}

/** The page a path belongs to (the longest matching link wins, so /radio/settings is not "Connection"). */
export function pageOf(path: string): (NavItem & { group?: string }) | undefined {
  const hit = ALL_NAV.filter((n) => (n.to === "/" ? path === "/" : path === n.to || path.startsWith(n.to + "/"))).sort((a, b) => b.to.length - a.to.length);
  return hit[0];
}

/** Pages whose label, hint or keywords contain every word typed. */
export function findPages(query: string) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return ALL_NAV;
  const hits = ALL_NAV.filter((n) => { const hay = `${n.label} ${n.hint} ${n.keywords ?? ""} ${n.group ?? ""}`.toLowerCase(); return words.every((w) => hay.includes(w)); });
  // A page whose name starts with what was typed comes first ("tr" finds Traceroute before Dashboard, which only mentions "trace" in its hint).
  const rank = (n: NavItem) => (n.label.toLowerCase().startsWith(words[0]) ? 0 : n.label.toLowerCase().includes(words[0]) ? 1 : 2);
  return [...hits].sort((a, b) => rank(a) - rank(b));
}

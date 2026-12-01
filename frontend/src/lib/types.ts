export interface Settings {
  radio_method: "auto" | "simulator" | "serial" | "tcp" | "ble";
  radio_address: string;
  trigger_prefixes: string[];
  hop_limit: number;
  allowlist: string[];
  blocklist: string[];
  byte_limit: number;
  multipart_enabled: boolean;
  max_parts: number;
  auto_send_parts: boolean;
  send_delay_s: number;
  wait_for_ack: boolean; ack_wait_s: number; send_retries: number; retry_hop_step: number;
  ai_fallback: boolean;
  query_rewrite: boolean;
  reason_across_topics: boolean;
  source_tag: boolean;
  modelfile_prompt: string; modelfile_model: string; modelfile_base: string;
  allowed_hosts: string[];
  spam_guard: boolean; spam_lift_notice: boolean; spam_strikes: number; spam_window_s: number; spam_timeout_min: number; spam_warn: boolean;
  auto_backup: boolean;
  temperature_unit: "C" | "F";
  map_tiles: boolean;
  distance_unit: "km" | "mi";
  mesh_record: boolean;
  mesh_questions: boolean;
  operator_chat_minutes: number;
  operator_public_post: boolean;
  operator_radio_config: boolean;
  daily_limit_default: number;
  node_daily_limits: Record<string, number>;
  memory_hours: number;
  mesh_retention_days: number;
  update_channel: "stable" | "beta";
  backup_keep: number;
  update_check: boolean;
  auto_update: boolean;
  wikipedia_update_check: boolean;
  wikipedia_auto_update: boolean;
  queue_when_limited: boolean;
  max_queued_per_node: number;
  ack_queued: boolean;
  rate_limit_queries: number;
  rate_limit_window_s: number;
  queue_max: number;
  llm_backend: "openai" | "mock";
  llm_base_url: string;
  llm_model: string;
  embed_backend: "ollama" | "hash";
  embed_base_url: string;
  embed_model: string;
  top_k: number;
  temperature: number;
  max_tokens: number;
  system_prompt: string;
}

export interface BackupItem { name: string; kind: "manual" | "auto" | "pre-update" | "before-restore" | "uploaded"; size: number; ts: number }
export interface BackupStatus { items: BackupItem[]; auto_backup: boolean; backup_keep: number; folder: string; total_size: number }

export interface MeshNode {
  id: string; num: number | null; name: string | null; short: string | null; hw: string | null; role: string | null;
  label: string | null; note: string | null; display: string; us: boolean; live: boolean; remembered: boolean;
  first_seen: number; last_seen: number; last_heard: number | null; age_s: number | null;
  hops: number | null; hops_measured: boolean; snr: number | null; rssi: number | null; via_mqtt: number | null; has_key: number | null;
  lat: number | null; lon: number | null; alt: number | null; pos_ts: number | null; pos_source: string | null;
  battery: number | null; voltage: number | null; channel_util: number | null; air_util_tx: number | null; uptime_s: number | null;
  temperature: number | null; humidity: number | null; pressure: number | null; metrics_ts: number | null;
}
export interface MeshSummary {
  nodes_total: number; heard_15m: number; heard_1h: number; heard_24h: number; direct: number; with_position: number;
  with_telemetry: number; via_mqtt: number; avg_channel_util: number | null; roles: Record<string, number>; hardware: Record<string, number>;
}
export interface MeshNodes { nodes: MeshNode[]; summary: MeshSummary; recording: boolean; retention_days: number; radio: string }
export interface TelemetryRow { ts: number; kind: string; battery: number | null; voltage: number | null; channel_util: number | null; air_util_tx: number | null; temperature: number | null; humidity: number | null; pressure: number | null }
export interface MeshNodeDetail { node: MeshNode; telemetry: TelemetryRow[]; positions: { ts: number; lat: number; lon: number; alt: number | null }[] }
export interface MeshData { recording: boolean; retention_days: number; size: number; datasets: Record<string, { rows: number; first: number | null; last: number | null }> }

export type MeshMetric = "battery" | "voltage" | "channel_util" | "air_util_tx" | "uptime_s" | "temperature" | "humidity" | "pressure";
export interface MeshSeries { metric: MeshMetric; hours: number; series: Record<string, [number, number][]> }
export interface MeshTrails { days: number; trails: Record<string, [number, number, number][]> }
export interface MeshSensors {
  hours: number; average: { temperature: number | null; humidity: number | null; pressure: number | null };
  nodes: { id: string; name: string; readings: number; last: number; temperature: number | null; humidity: number | null; pressure: number | null }[];
}
export interface MeshReading { ts: number; node_id: string; node_name: string | null; node_short: string | null; node_label: string | null; kind: string;
  battery: number | null; voltage: number | null; channel_util: number | null; air_util_tx: number | null; temperature: number | null; humidity: number | null; pressure: number | null; snr: number | null; hops: number | null }
export interface MeshPacketTrend { days: number; hours: [number, number][]; kinds: [string, number][] }
export interface MeshHopTrend { days: number; hours: [number, number, number][]; summary: { packets: number; average_relays: number | null; share_direct: number | null; furthest: number | null } }

export interface TraceHop { num: number | null; id: string | null; name: string | null; snr: number | null; lat: number | null; lon: number | null }
export interface TraceRow {
  id: number; ts: number; node_id: string; node_name?: string | null; hop_limit: number; status: "ok" | "timeout" | "error"; detail: string | null;
  latency_ms: number | null; relays_towards: number | null; relays_back: number | null; path_towards: TraceHop[] | null; path_back: TraceHop[] | null;
}
export interface TraceState { id: number; status: "waiting" | "ok" | "timeout" | "error"; node_id: string; detail?: string | null; trace?: TraceRow }
export interface MeshLink {
  id: string; name: string; lat: number | null; lon: number | null; distance_km: number | null; packets: number;
  snr_avg: number; snr_min: number; snr_max: number; rssi_avg: number; rssi_min: number; rssi_max: number; last: number;
}
export interface MeshLinks { days: number; us: { lat: number; lon: number } | null; links: MeshLink[]; farthest: { id: string; name: string; distance_km: number } | null }

export interface Health {
  radio: "meshtastic" | "simulator";
  queue: number;
  knowledge_base: "index" | "demo";
  indexing: string;
  queries: number;
  avg_latency_s: number;
}

/** Linux only: what to try when a USB radio will not connect, worked out from the device files and who we are. */
export interface RadioHelp {
  title: string; why: string; steps: string[]; commands: { label: string; text: string }[]; docker: boolean; open: boolean;
  facts?: Record<string, string | number | number[]>;
}
export interface RadioStatus {
  active: "meshtastic" | "simulator";
  connected: boolean;
  method: string;
  address: string;
  node_id: string;
  error: string | null;
  device: { short_name?: string; long_name?: string; hw?: string };
  help: RadioHelp | null;
  last_rx: number | null;
  rssi: number | null;
  snr: number | null;
}

export interface RadioNode {
  id: string;
  short: string;
  long: string;
  hw?: string;
  snr: number | null;
  last_heard: number | null;
  hops_away: number | null;
  battery: number | null;
  is_self: boolean;
  blocked: boolean;
  allowed: boolean;
}

export interface QueryChunk { title: string; text: string; score: number; section?: string }
export interface QueryRow {
  id: number;
  ts?: number;
  sender_id: string;
  sender_name: string;
  question: string;
  answer?: string;
  parts?: string[];
  part_count?: number;
  bytes?: number;
  byte_limit: number;
  latency_s: number;
  sources: string[];
  debug: { prompt: string; compressed: boolean; chunks: QueryChunk[]; demo?: boolean; fallback?: boolean; mesh?: boolean };
  /** What became of the messages that went out for this answer (absent for the simulator, which sends nothing over the air). */
  delivery?: { state: DeliveryState | null; parts: DeliveryPart[] };
  /** True when it arrived over the WebSocket just now (drives the typewriter reveal). */
  live?: boolean;
}

export interface Hardware {
  cpu: string; cores: number; ram_gb: number; arch: string; os: string;
  gpu: { name: string; vram_gb: number } | null;
  board: string | null; disk_free_gb: number;
}
export interface ModelSuggestion { tag: string; size_gb: number; blurb: string; recommended: boolean; fits?: boolean }
export interface HardwareInfo {
  hardware: Hardware;
  suggestions: { llm: ModelSuggestion[]; embed: ModelSuggestion[]; speed: string; note: string };
}

export interface InstalledModel { name: string; size_gb: number; params: string }
export interface PullJob { tag: string; state: "running" | "done" | "error"; status: string; completed: number; total: number; error: string | null }

export interface Zim {
  name: string; path: string; title: string; entries: number; articles: number;
  status: string; indexed_articles: number; indexed_chunks: number; last_indexed: number | null; error: string | null;
}
export interface IndexProgress {
  state: "idle" | "running" | "paused" | "done" | "error";
  zim: string; entries_done: number; entries_total: number; articles: number; chunks: number;
  articles_per_s: number; eta_s: number | null; error: string | null;
  params: { max_articles?: number | null; lead_only?: boolean };
  mode?: "all" | "fast"; phase?: "all" | "first" | "rest"; phase_label?: string;
}
/** Moving a library between computers (backend bundle.py). */
export interface ExportItem { name: string; title: string; available: boolean; problem: string | null; zim_bytes: number; articles: number; indexed_chunks: number; status: string }
export interface ExportPlan { items: ExportItem[]; total_chunks: number; index_bytes: number; embedder: string | null; free_bytes: number }
export interface BundleItem { name: string; title: string; zim_bytes: number; entries?: number; articles?: number; index: { chunks: number; articles?: number; status?: string; phase?: string } | null }
export interface BundleManifest { format: number; app_version: string; created: number; embedder: string | null; dim: number | null; index_bytes: number; items: BundleItem[] }
export interface ImportStatus {
  phase: "idle" | "receiving" | "checking" | "installing" | "indexing" | "done" | "error";
  message?: string; error?: string | null; received?: number; total?: number | null; started?: number; finished?: number | null;
  result?: { added: string[]; replaced: string[]; chunks: Record<string, number>; embedder: string | null; matches_settings: boolean | null; node_embedder: string | null } | null;
}
export interface KbStats { articles: number; chunks: number; disk_bytes: number; last_indexed: number | null; embedder: string | null }
export interface CatalogEntry { variant: string; filename: string; date: string; size: string; url: string; description: string }
export interface DownloadJob {
  id: string; url: string; filename: string; state: "running" | "paused" | "done" | "error" | "cancelled";
  bytes: number; total: number; speed: number; eta_s: number | null; error: string | null;
}
export interface SearchResult { title: string; section: string; text: string; score: number; detail: Record<string, number | null> }

export interface TryResult {
  parts: string[]; bytes: number[]; byte_limit: number; raw: string; compressed: boolean; fallback?: boolean; mesh?: boolean; searched_as?: string; latency_s: number;
  chunks: { title: string; section: string; score: number; text?: string }[];
}
export interface WizardState { done: string[]; skipped: string[]; finished: boolean; step: number }

export type DeliveryState = "sent" | "relayed" | "delivered" | "unconfirmed" | "failed";
export interface DeliveryPart { packet_id: number; part: number; state: DeliveryState; detail: string | null; to: string; updated: number }

export interface MessageThread { node_id: string; name: string; id: number; ts: number; direction: "out" | "in"; text: string; until: number | null; chatting: boolean }
export interface ChatMessage {
  id: number; ts: number; direction: "out" | "in"; node_id: string | null; channel: number | null; text: string;
  packet_id: number | null; simulated: boolean; delivery: DeliveryPart | null;
}
export interface ChatThread { node_id: string; name: string; messages: ChatMessage[]; chatting: boolean; chat_until: number | null; radio: string }
export interface PublicPosts { enabled: boolean; connected: boolean; channels: { index: number; name: string }[]; posts: ChatMessage[]; gap_s: number }

export type LiveEvent =
  | ({ type: "query" } & QueryRow & { parts: string[] })
  | { type: "rx"; from: string; name: string; dm: boolean; rssi: number | null; snr: number | null }
  | { type: "radio"; status: RadioStatus }
  | { type: "delivery"; packet_id: number; state: DeliveryState; detail: string | null }
  | { type: "message"; node_id: string | null; direction: "out" | "in" }
  | { type: "cleared"; since?: number; ids?: number[] }
  | { type: "error"; detail: string };

export interface WikiPackage {
  id: string; name: string; variant: string; approx_mb: number; needs_mb?: number; recommended: boolean; blurb: string; good_for: string;
  state: "available" | "downloading" | "paused" | "indexing" | "ready" | "downloaded" | "error";
  progress: number; filename: string | null; articles: number; detail: string | null;
  installed_edition?: string | null; update?: WikiUpdateInfo | null;
}

export interface UpdaterState { state: string; message: string; current?: string | null; target?: string | null; failed_versions?: string[] }
export interface AppUpdateStatus {
  version: string;
  install: { kind: "docker" | "docker-manual" | "git" | "other"; steps: string[] };
  check_enabled: boolean; auto_update: boolean; can_apply: boolean; reason: string | null;
  checked: number | null; last_error: string | null;
  channel: "stable" | "beta";
  latest: { tag: string; url: string; notes: string; beta: boolean } | null; update_available: boolean;
  last_update: { from: string; to: string; ts: number; backup: string; result: string; downgrade?: boolean } | null;
  updater: UpdaterState | null; updater_outdated: boolean;
  on_beta: boolean; can_leave_beta: boolean; leave_beta_steps: string[]; idle_reason: string | null;
  result?: { ok: boolean; outcome: string; message: string };
}
export interface WikiUpdateInfo { package: string; name: string; installed: string; latest: string; size_mb: number; needs_mb: number; replaces: string[] }
export interface WikiUpdateStatus {
  check_enabled: boolean; auto_update: boolean; checked: number | null; error: string | null;
  available: WikiUpdateInfo[];
  last: Record<string, { result: string; to: string; ts: number; message?: string }>;
  result?: { ok: boolean; message: string };
}

export type RcValue = string | number | boolean;
export interface RcField { name: string; label: string; kind: "bool" | "enum" | "int" | "float" | "string"; value: RcValue; choices?: string[]; min?: number; max?: number; help?: string; risk?: string }
export interface RcSection { name: string; kind: string; label: string; fields: RcField[] }
export interface RcBackup { id: number; ts: number; reason: string; radio: string | null }
export interface RcView { connected: boolean; writable: boolean; sections: RcSection[]; backups: RcBackup[]; radio: string | null; excluded: { name: string; why: string }[]; error?: string }
export interface RcChange { section: string; field: string; label: string; old: RcValue; new: RcValue; risk: string | null }
export interface RcSaved { changed: RcChange[]; message: string; restarting?: boolean }

export interface LimitNode {
  id: string; name: string; last_heard: number | null; asked_today: number; asked_total: number; last_asked: number | null;
  custom_cap: number | null; cap: number; blocked: boolean; allowed: boolean; strikes: number; timeout_left: number | null;
}
export interface LimitsData { default_cap: number; allowlist_active: boolean; nodes: LimitNode[] }

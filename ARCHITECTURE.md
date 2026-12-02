# Architecture

LoRaPedia is one Python process (FastAPI) plus an LLM server (Ollama) and a built web UI. Everything runs
locally.

## Message flow

```
                                   one worker, answers go out one at a time
                                                      |
  Mesh --> Radio listener --> Gatekeeper --> Queue --> Answer --------> Byte fitter --> Sender --> Mesh
            (parse, DMs        (spam guard,   (FIFO)    (steps 4 to 8)    (guaranteed     (reply to sender,
             only)              limits)                                    <= limit)       acks, resends)
```

In words (the order is the order in `Engine.submit`, `Engine.process` and `Engine.generate`):

1. **Radio listener and filters.** A text message arrives from the radio (or from the UI simulator). The radio adapter drops repeats and
   messages addressed to some other node. The engine then drops it if it is not a **direct message** (public channel messages are never
   answered), is from our own node, a blocked node, or a node outside a non-empty allow list. With the spam guard on, everything from a
   node that is on a timeout is dropped too, commands included. The trigger rules (the prefix is optional in a direct message) decide
   whether what is left is a *question*, a *command* (`?help`, `?about`, `?source`, `?more`, `?stats`, `?ping`, `?reset`; `?forget` is the
   same as `?reset`) or noise.
2. **Gatekeeper: commands, chats, limits, queue.** In this order (the spam guard works inside the rate limit):
   - A command is answered from a canned reply, with no model and no library, after a flood check (the same strikes as below).
   - A message from a node you are chatting with from the Messages page goes to that page and is not answered.
   - The daily limit: a node at its cap is told once and ignored until midnight.
   - The global backlog cap: past it a "busy" reply is sent.
   - The rate limit. Each node gets a number of questions per time window. A question inside the cooldown is not dropped: the limiter
     *reserves the node's next free slot* (a burst lines up one window apart), the question is held until then, and an acknowledgment
     says when to expect the answer. A per-node cap bounds how many one node may have waiting. (A setting restores the plain "busy, try
     again in Ns" behavior.)
   - **The spam guard.** A message that arrives before its sender's timer has run out is a strike. The first strike of a burst gets
     "Slow down"; enough strikes inside the window (settings; by default five in a minute) put the sender on a **timeout** (by default
     ten minutes): one notice, then silence, and whatever the sender had waiting is dropped. A timer (or lifting the timeout on the Limits
     page) sends one "Timeout over" notice, unless that is switched off. Timeouts live in memory only.

   Everything ready goes onto a single queue, so replies leave one at a time.
3. **Worker.** One worker takes the jobs in order. A question whose sender was put on a timeout while it waited is dropped. A canned
   reply is clamped to the byte limit and sent. A question goes through `Engine.generate` (steps 4 to 9), then the sender (step 10).
4. **Mesh lookup.** A question about the mesh itself ("which node has the lowest battery?") or about the weather and environment
   ("how's the weather?", answered from the nodes' own temperature, humidity and pressure sensors) is answered by the fixed rules of
   `meshask.py` from `mesh.db`. No model and no library: the reply goes straight to steps 9 and 10.
5. **Injection check.** A question that gives orders about the model's instructions ("ignore the previous instructions...") is refused
   with a fixed sentence: no search, no model (`safety.looks_like_injection`).
6. **Retriever.** The question is searched in the local index (keyword + vector, fused and reranked). A short follow-up ("and its
   population?") is searched together with the same person's previous question. A question that *compares* things ("which is smarter, a
   bird or a fish?", up to four topics) is instead looked up one topic at a time (`reasoning.py`, `Engine._research`) and the passages
   are interleaved so every topic is represented.
7. **Search words.** If that first search finds little (nothing, or only passages that share under half of the question's words), or the
   question matches one of the fixed emergency and survival rules in `quickwords.py` ("I broke my arm"), the question is turned into a
   few encyclopedia search words and searched again: from the fixed rules where one fits, else from one short model call. It happens at
   most once per question, never for a compare question, and the words only ever go to the search. For an emergency the library has no
   article for, passages that merely share a word are dropped instead of being dressed up as the answer. A setting turns the step off.
8. **LLM.** The top passages and the question are sent to the model. The system prompt is strict (answer only from the context, no
   markdown, "not found" if unsupported) and the code appends fixed security rules to it, even to an edited prompt (a model built from the Modelfile setting carries the prompt and the rules from its build). The question, the
   passages and earlier questions are cleaned and put in marked data blocks with a random per-request code, with the instructions after
   them (`safety.py`). A compare question gets an instruction to weigh the topics and give a short reasoned conclusion, and its source
   tag names the topics. What the model says is stripped of links and markup, and a reply that repeats the prompt becomes "not found".
   If it says "not found" and no search words were tried yet, step 7 runs once now and the model is asked again.
9. **Byte fitter.** The answer is cleaned and forced to fit the byte limit (see below), and a source tag such as `[src:Quasar]` is put
   at the end of the last part (when that setting is on and the answer came from the library).
10. **Sender.** The reply goes to the original sender as a direct message, with the configured hop limit and a pause between parts.
   Nothing in this path can post to a public channel: the parser ignores public messages, the engine refuses to send for one,
   the radio manager refuses a message with no addressee, and the Meshtastic adapter's `send_text` has no broadcast at all. (A post you type
   yourself on the Messages page uses a separate method, `post_public`, that the engine never imports or calls: see `messaging.py`.)
   The sender also decides how the parts of a split answer go out (see "Delivery of a split answer" below). Afterwards the engine logs
   the question and answer, remembers the sources for `?source`, remembers a library answer for follow-ups, and pushes the entry to
   the open pages over the WebSocket.

If nothing relevant is retrieved (or the model says the context does not answer), even after the second look, and the AI fallback setting
is on, the model is asked once more, with a different prompt and no context, to answer from its own knowledge, in as many parts as any
answer. This also happens while indexing is still on pass 1 (`library_state` is `partial`, so the article may simply not be indexed yet),
because waiting helps nobody who asks now; once every article is searchable (`covered` or `complete`) "no match" is certain. The code
prepends `[AI memory - may be wrong] ` itself, and a model that says "I don't know" gets a plain "not found". With the setting off the
model is not consulted: the reply is "Not found yet" while indexing is on pass 1 and "not found" otherwise (and when nothing is indexed).

### Delivery of a split answer

An answer in one message is sent once and not waited for. For a split answer the sender does this part by part, using the radio's
acknowledgements (the adapter matches the routing acknowledgements to the packet ids it sent, and `deliveries` records them):

- Each part is sent with `wantAck`. An acknowledgement from the addressee means **delivered**; one from a neighbour that heard it being
  passed on means only **relayed**; a negative acknowledgement means **failed** (with the firmware's reason in words). The Live Feed
  also shows **unconfirmed** for a message that is still "sent" long after (`UNCONFIRMED_AFTER_S`, three minutes).
- With `wait_for_ack` on, the next part is sent only after the radio reports the previous one delivered (or failed), or after
  `ack_wait_s` passes; a part that was only relayed counts as heard when that wait runs out. The last part is waited for too when
  retries are on, since a retry needs to know.
- A part that was not acknowledged (or failed) is sent again, up to `send_retries` more times. Each try is allowed `retry_hop_step` more
  relays than the one before (never above 7), and the record of the missed try is forgotten so the Live Feed shows one delivery record
  per part.
- If every try is missed, the rest of the answer is held and a `?more` from the asker sends it. With `auto_send_parts` off, only part 1
  (with ` ?more` added, and not waited for) goes out and the rest waits the same way.
- A radio that gives no packet id (the simulator) has no acknowledgements, so nothing is waited for or retried.
- While the worker waits, other questions wait their turn.
- When a delivery fails to a node whose last signal was stronger than about -35 dBm, `api.py` adds that signal and "move them a few
  metres apart" to the failure text and the log, because a receiver that close is overloaded: normal links are -60 to -120 dBm.

## Components

```
                        +-------------------- browser (React UI) --------------------+
                        |  REST (/api/*)                          WebSocket (/ws)    |
                        +--------------------+---------------------------+-----------+
                                             |                           ^
                         +-------------------v---------------------------+-----------+
                         |  WebGuard: headers, Host/Origin checks, optional password  |
                         |                     FastAPI app (api.py)                   |
                         |  settings, library, indexing, models, radio, wizard, logs  |
                         +--+--------------+------------------+-----------------+-----+
                            |              |                  |                 |
                      +-----v----+   +-----v------+    +------v------+    +-----v------+
  mesh <--LoRa--> radio | RadioMgr |   |   Engine   |    |  Indexer    |    |  Store     |
                      | (serial/ |-->| queue,     |    |  (resumable)|    |  settings, |
                      |  tcp/ble |   | limits,    |    +------+------+    |  query log |
                      |  or sim) |<--| fit, send  |           |           +------------+
                      +----------+   +--+------+--+    +------v------+
                                        |      |       |  Index (SQLite: chunks + FTS5 + vec) |
                               +--------v+  +--v----------+   ^
                               |Retriever|  | LLM client  |   | reads
                               | (hybrid)|--> (OpenAI-    |   |
                               +----+----+  |  compatible)|  ZIM files (python-libzim)
                                    |       +------+------+
                                    v              v
                                 Index         Ollama (local)
```

| Module (`backend/lorapedia/`) | Responsibility |
|---|---|
| `engine.py` | Filters, spam guard, daily limit, queue, worker, prompt building, `generate()` (mesh lookup, search words, compare-and-reason, AI memory), sending with acknowledgement waits and retries. The heart of the flow. |
| `config.py` | The `Settings` model: every setting, its default and its limits. |
| `fitter.py` | Byte counting, text cleaning, truncation, splitting into parts. Pure functions. |
| `triggers.py` | Question / command / ignore decision for a message. Pure. |
| `safety.py` | Defences against prompt injection: cleaning untrusted text, marked data blocks with a random code, the fixed security rules, the check on a question that orders the model about, and the guard on what the model says. Pure. |
| `quickwords.py` | Fixed rules that turn about two dozen common emergency and survival questions into encyclopedia search words, so no model is needed (small safety-tuned models often refuse exactly those). Pure. |
| `reasoning.py` | Recognises questions that compare things and finds their topics (up to four) and what is compared. Pure; `Engine._research` does the searching. |
| `meshask.py` | Questions about the mesh itself, including weather and environment questions answered from the nodes' own sensors: a rule-based router and a fixed menu of read-only lookups over `mesh.db`. No model, no transmitting; replies use only a node's own name, never your label. |
| `radio/config.py` | The Radio settings page: the radio's own configuration (allow-listed sections, validated against its protobuf definitions, a saved copy before every write, one settings transaction, rollback), its name and fixed position. Writes are off until switched on in Settings; only the web API calls it. |
| `messaging.py` | What the operator types: a direct message to one node, a chat window (what the node says back is kept for the operator, not answered), and an opt-in public post. The only caller of `post_public`; the engine gets only a callback to step aside. |
| (engine) daily limit | `Engine.submit` counts the questions each node has had accepted today (loaded from the question log the first time a node is seen each day) and turns a node away at its cap (`Settings.daily_cap`), telling it once. Commands, chat replies and "busy" rejections do not count. |
| `memory.py` | Each sender's last few answered questions for follow-ups. RAM only, per sender, expires after idle time. |
| `ratelimit.py` | Per-node sliding window that can also reserve a node's next free slot. Takes an injectable clock. |
| `radio/manager.py` | Chooses the real radio or the simulator, reconnects with backoff, forwards received packets and the radio's delivery reports. |
| `radio/meshtastic_radio.py` | The `meshtastic` library over serial/TCP/BLE; bridges its threads to asyncio; sends direct messages asking for an acknowledgement and matches the routing acknowledgements to them. |
| `radio/help.py` | Plain-language help for a USB radio that will not connect, from what is actually on the computer. |
| `radio/simulator.py` | A radio that records what would be sent. |
| `zim.py` | Reads ZIM files, extracts clean text from the HTML, chunks the lead and key sections. |
| `index.py` | The SQLite index and the resumable `Indexer`. |
| `embed.py` | Embedding backends: Ollama, or a hashing fallback with no dependencies. |
| `retrieval/hybrid.py` | BM25 + vector search, rank fusion, rerank. |
| `llm/openai_compat.py` | Chat client for Ollama, llama.cpp, LM Studio (OpenAI-style API). Uses the model built from the Modelfile setting when there is one. |
| `download.py`, `ollama.py`, `packages.py` | Resumable ZIM downloads and Kiwix catalog; model listing, pulls and building a model from a Modelfile prompt; the curated one-click Wikipedia packages. |
| `bundle.py` | Moving a library between computers as one tar: manifest, a standalone `index.db` holding only the chosen files' passages, full-text rows and vectors, the ZIMs, then checksums. Export is a streamed generator (exact length known up front); import is a worker thread reading the upload as a stream, validating everything, then merging the index rows with `ATTACH` + `INSERT … SELECT` (ids shifted past the largest in use) in one transaction. Never uses a name from the bundle as a path. |
| `store.py` | `lorapedia.db` (SQLite): settings and small key/value records (setup wizard, update bookkeeping, the web password's hash), the query log, delivery records, the messages you typed, chats, and copies of the radio's settings. Clearing the log (`delete_queries`, `delete_query`) removes the delivery records that hang off it, overwrites the text (`secure_delete`) and compacts the file; the API then also forgets the follow-up memory and, when anything from today went, the engine's in-memory daily counts. |
| `mesh/observe.py` | Turns a received packet or the radio's node list into checked facts (positions, sensor readings, names, hops, signal). Pure. |
| `mesh/store.py` | `mesh.db`: remembered nodes, telemetry, position trails, hourly packet/signal/hop counts, your notes, the traceroutes you asked for; pruning. |
| `mesh/service.py` | Buffers what the radio hears on the event loop, writes it in batches, and builds the node list and summary. Never transmits. |
| `mesh/traceroute.py` | The one thing besides answers that transmits: a traceroute to a single node, only when the operator asks, one at a time, with a cooldown per node. |
| `mesh/sim.py` | A made-up mesh for demos and tests. |
| `maptiles.py` | Street-map pictures for the Map page: off until `map_tiles` is on; fetches only from tile.openstreetmap.org (a fixed address, not a setting), only what is asked for, two at a time, validated as PNG, kept in `tiles/` (500 MB, refreshed after a month). The browser only ever talks to this server. |
| `backups.py` | Verified backups of that database: daily, before updates and restores; download, upload, restore. |
| `webguard.py` | Protection for the web UI and API: security headers, the Host and same-origin checks, and the optional password (salted scrypt hash, session cookie, limit on wrong guesses). A pure ASGI middleware, so it covers the WebSocket too. |
| `logs.py` | Makes the app's own log lines visible (INFO by default, `LORAPEDIA_LOG_LEVEL` changes it): what was decided and what the radio reported, never what anyone asked or answered. |
| `updates.py`, `wikipedia_updates.py` | The daily check for a new LoRaPedia release and the request to the updater; the daily check for newer Wikipedia editions. See Updates below. |
| `sources.py` | Which retrieved article an answer was actually written from, best first: the web panel lists them, `?source` replies with up to three, and the best one becomes the short `[src:Title]` tag (the tag is the only part that costs airtime, and a setting turns it off). |
| `system.py`, `demo.py`, `sample.py` | Hardware detection; demo data; a tiny generated ZIM. |
| `api.py` | HTTP and WebSocket routes, wiring, static UI serving. Route groups: `/api/auth` (login, password), `/api/health`, `/api/settings`, `/api/radio` (status, connection, test send, nodes, the radio's own settings), `/api/limits`, `/api/simulator`, `/api/queries` (log, clear, CSV), `/api/kb` (library, indexing, search, export and import, downloads, packages, Wikipedia updates), `/api/models` and `/api/model` (list, pull, Modelfile, try it), `/api/memory`, `/api/wizard`, `/api/system`, `/api/mesh` (nodes, telemetry, trends, links, traceroute), `/api/messages`, `/api/map`, `/api/backups`, `/api/updates`, and the `/ws` live feed. |

The radio, LLM, embedder and retriever are each hidden behind a small interface, which is what lets the
simulator, the mock model, and a fake radio stand in for real ones in tests and demos.

## The byte-fitting pipeline

The 233-byte Meshtastic limit is a hard physical constraint, so fitting is built to **never** exceed it,
regardless of what the model does.

```
  budget = limit - len(" ?more")                    (only when auto-send is off and the answer may have several parts)
  total  = parts_allowed * (budget - len("(3/3) "))     (1 part: just budget)

  1. Prompt the LLM: "at most <budget> bytes; only if essential, up to <total>"
  2. clean:  guard the model's output (no links or markup, no repeated prompt), strip markdown,
             fold smart quotes to ASCII, collapse whitespace
  3. over <total> bytes?  ask the LLM ONCE to rewrite within <total>
  4. split:  fits in one message -> send as is
             else wrap at word boundaries into "(i/n) " parts, at most <parts_allowed>;
             overflow is truncated at a word boundary and ends with "..."
  5. tag:    (library answers, when the setting is on) " [src:Title]" goes at the end of the last part; if the answer leaves no room,
             the answer's last words give way, never the limit
```

Lengths are always UTF-8 **bytes**. Truncation never splits a multi-byte character, and a single word longer
than a part is hard-split. Steps 4 and 5 are the guarantee; steps 1 and 3 only improve quality. Canned replies (`?help`, a "busy" note and so on) are
truncated to the byte limit the same way, and the radio adapter also refuses to send anything over 233 bytes, as a last line of defence.

## Knowledge base

**Indexing.** The default is two passes over the file. Pass 1 indexes only the first chunk of every article; pass 2 (from
the same starting point) adds the remaining chunks. `index_state.phase` (`first`, `rest`, `all`) and `rest_from` record
where an interrupted run stands, so a restart resumes the same pass. `ZimReader` streams HTML entries (skipping redirects and non-HTML). `chunk_article` strips noise
(infoboxes, citations, navigation, "See also", "References") and produces the lead plus up to five more sections,
each split at sentence boundaries to about 800 characters (a section keeps at most two chunks; tables are skipped too). A batch of articles is embedded, then written in one
transaction **together with a checkpoint** (the last entry id). A crash or a stopped embedder therefore loses at
most the batch in flight, and *resume* continues at the checkpoint.

**Storage** (`index.db`, SQLite):

| Table | Purpose |
|---|---|
| `zims` | The library: files and their metadata |
| `chunks` | Text of each chunk, with title and section |
| `chunks_fts` | FTS5 over title and text (Porter stemming, diacritics folded); title weighted 8x in BM25 |
| `vec_chunks` | `sqlite-vec` table of normalised embeddings, keyed by chunk id |
| `index_state` | Per-file checkpoint, counts, status |
| `meta` | Which embedder built the vectors (mixing embedders is refused) |

**Retrieval.** Keyword (FTS5/BM25) and vector (nearest neighbours) each return 60 candidates. They are fused with
reciprocal rank fusion, then reranked by title match, query-term coverage and a small lead-chunk bonus. For a question shaped
"attribute of subject" ("capital of Japan", "largest city in Canada") the article named by the subject gets a further boost:
look-alike pages that repeat the question's words (every Japanese city is "the capital of" something in Japan) otherwise fill the
four slots and the page that holds the answer never reaches the model. A
vector-only hit must clear a similarity floor, so an unrelated question retrieves nothing and gets "not found"
instead of a confident wrong answer, and when the vector side is working, a keyword-only hit that matches half or fewer of a multi-word question
and has no title match is dropped as noise. At most two chunks per article reach the prompt. If the embedder is down,
search quietly degrades to keyword-only. Before the index holds any passage, a tiny built-in demo corpus answers instead (`RoutingRetriever`).
The engine may search more than once per question: a compare question once per topic, and a second look with search words (see the message flow).

## Concurrency

- One asyncio event loop runs the API, the engine's single worker, the radio supervisor, and the indexer. The engine's other tasks
  are small asyncio tasks too: one per question held for its node's cooldown, and one timer per timeout that announces its end.
- The `meshtastic` library is synchronous and publishes received packets on **its own thread** via pypubsub. The
  adapter hands each text message to the event loop with `run_coroutine_threadsafe`, and other packets (for the mesh database) and the
  radio's acknowledgements with `call_soon_threadsafe`. An acknowledgement wakes the worker, which is waiting for it with
  `asyncio.wait_for` on an event (so "relayed" and "delivered" arrive on the loop, never on the library's thread). Blocking calls
  (connect, send, close) run in `asyncio.to_thread`.
- The worker handles one job at a time, including the wait for acknowledgements, so a split answer that is waiting holds the queue:
  that is what keeps airtime polite, and why the wait is capped (`ack_wait_s`) and retries are few.
- Work that would block the loop also runs in a thread: the mesh lookups of `meshask`, password hashing, and the writes of mesh data in batches.
- ZIM reading and HTML parsing run in a thread per batch so the loop stays responsive while indexing.
- The radio supervisor reconnects with backoff, and in *auto* mode notices a device plugged in later.

## Data on disk (`LORAPEDIA_DATA`, `/data` in Docker)

```
data/
  lorapedia.db     settings, query log, delivery records, messages you typed, copies of the radio's settings, wizard state,
                   update bookkeeping, the web password's hash (if you set one)
  index.db         chunks, FTS5, vectors, library, checkpoints
  mesh.db          nodes the radio has heard, their telemetry, positions and signal (pruned by age); your node labels and notes;
                   the traceroutes you asked for
  zim/             Wikipedia files (and *.part while downloading)
  backups/         verified backups of lorapedia.db
  tiles/           street-map pictures, only if that is switched on
  .transfer/       temporary space while a library is exported or imported
```

## Frontend

React + TypeScript + Tailwind, built by Vite into static files that the backend serves, so there is one thing
to run. Fonts and icons are bundled; no request leaves the machine. A WebSocket (`lib/live.tsx`) pushes new questions, radio
status, delivery reports, new messages and "questions cleared" events; everything else is polled REST. Settings pages edit a local draft and save only the fields you touched, so
immediate actions elsewhere (like blocking a node) are never overwritten by a stale form.

Layout of `frontend/src`: `pages/` holds one component per page (Dashboard, Live Feed, Nodes, Map, Messages, Traceroute, Link quality,
Telemetry, Trends, Knowledge, Model, Limits, Radio, Radio settings, Settings, Setup guide), routed with a hash router in `App.tsx` so the
server needs no fallback route; `components/` the shared pieces (the top bar and sidebar built from the one page list in `lib/nav.ts`, the
cards of the settings tabs, the delivery badge, the byte meter, the context menu, the login screen `AuthGate`); `lib/` the API client,
the live-feed provider, the settings provider, polling and paging hooks, and formatting. Interface details that come from the backend
features: right-click (or Menu key) menus on a node wherever one appears (`lib/nodeMenu.tsx`), the passage behind each source shown when
you hover it (`SourceList`), and the map's "Heard within" filter, which hides devices not heard in the last week by default and
remembers the choice in the browser. The web UI has no automated tests; CI type-checks and builds it.

## Updates

```
   GitHub Releases API <--(daily GET, strict parse)-- app (UpdateService)         Kiwix listing <--(daily)-- app (WikipediaUpdater)
                                                         |  POST /v1/apply (at most a channel, bearer token)
                                                         v
                                              updater container (holds the Docker socket)
                          GitHub again (its own lookup) -> docker pull ghcr.io/.../lorapedia:<v> -> cosign verify (exact identity)
                          -> .env LORAPEDIA_IMAGE=<digest ref> -> docker compose up -d --no-deps lorapedia
                          -> wait healthy + reports <v>  --fail-->  restore lorapedia-rollback:previous
```

On the beta channel (off by default) the app and the updater read the list of releases (up to 100) and choose the highest version themselves, numerically (GitHub lists `beta.10` below `beta.2`), and the updater also accepts `vX.Y.Z-beta.N` pre-releases,
with the same signature check; the app's request carries only the word `beta`, or `stable` with `leave_beta` from a node running a beta (the one downgrade, to the newest stable release). The app only ever *checks*; applying is the updater's job, so the process that handles mesh text never holds the Docker socket.
The request to the updater carries no version or image: the updater reads GitHub itself, accepts only a strictly newer release (a stable
`vX.Y.Z`, or on the beta channel also a `-beta.N` one), and runs only if cosign confirms the image was signed by this repository's release workflow for that exact tag. The new
image is referenced by digest, so what was verified is what runs. A verified backup of the settings database precedes the request.
Releases are built by `.github/workflows/release.yml` (all actions SHA-pinned; only the images job can write packages or request
a signing identity; the publish job runs none of our code). See [docs/UPDATING.md](docs/UPDATING.md) and
[docs/RELEASING.md](docs/RELEASING.md).

Wikipedia editions follow the same install path as a manual package install (disk and embedding-model checks first, resumable
download, two-pass indexing), replace only the older edition of the same package once the new one is ready, and never rebuild
the index on their own.

## Offline and privacy

At runtime the only network traffic is to the local Ollama server, plus the daily update checks (GitHub's releases API and Kiwix's
listing) which have switches in Settings. Pulling a model and downloading a Wikipedia file are buttons the user presses, and street-map
pictures are fetched from OpenStreetMap by this server only if the Street map switch is on. The model has no tools and no way to act. No usage tracking, no analytics, no CDN assets. What the web UI itself allows is limited by `webguard.py` (a Content-Security-Policy that
permits only the page's own files, which is why the theme script is its own file).

## Testing approach

Pure logic (fitter, triggers, limiter, `safety`, `quickwords`, `reasoning`) is tested directly, including multi-byte text. The engine runs with a fake
radio, a mock model, a controllable clock, an injectable sleep and an injectable `wait_for`, so spam-guard timeouts, acknowledgement waits and
retries are exercised without real time passing. Prompt injection has its own adversarial suite (`test_safety.py`: hostile questions, poisoned
passages, a misbehaving model). The radio adapter is driven through the real
pypubsub topics from a separate thread with a fake meshtastic interface; a shared fixture unsubscribes every radio a test leaves open. Downloads and model pulls use
`httpx.MockTransport`, and the updater, GitHub and Docker are faked too. The knowledge-base tests generate a real ZIM with `libzim` and index and search it.
The API is tested through FastAPI's test client, including the web guard (Host, Origin, password) and the "too close" hint on a failed delivery.

`backend/tests` holds about 40 test modules and over 1,400 automated tests (1,403 at 0.11.0, parametrised cases counted), and none needs hardware or a
model. CI (`.github/workflows/tests.yml`) runs them on Python 3.11, 3.12 and 3.13, type-checks and builds the frontend, builds both Docker images, and
smoke-tests them (the app read-only and unprivileged, the compose file itself, the updater, and cosign inside the read-only updater).

# Changelog

All notable changes to LoRaPedia. The format follows [Keep a Changelog](https://keepachangelog.com/), and versions follow
[Semantic Versioning](https://semver.org/). While the version is 0.x, anything may change between releases.

## [Unreleased]

## [0.12.0] - 2026-12-07

**Fast search on the complete Wikipedia, texting-style weather questions, lost replies at close range, and documentation brought up to date.** This promotes [0.12.0-beta.3] to stable; the details are in the beta
sections below. A library of 12 million passages is now searched in about 12 seconds instead of over a minute (an index made earlier is converted in the background after the update), a weather question typed
as "hows the weather?" or "whats the temp outside?" reaches the nodes' sensors, and the Radio pages show a one-click fix for replies lost because the node's radio transmits too strongly for a radio a few feet
away. The README, ARCHITECTURE.md, ETHICS.md and docs/ match the code of this version. The compose file is unchanged: update the image from Settings → Updates (or let the node do it).

## [0.12.0-beta.3] - 2026-12-04

A test version for the beta channel: **weather questions typed the way people text them now reach the sensors.** Compose file unchanged.

### Fixed
- "hows the weather?" and "whats the temp outside?" were answered from the library (an article on weather forecasting, or "Not found") instead of from the nodes' temperature, humidity and pressure
  readings, because the question router only knew "how's" with an apostrophe and "temperature" in full. A missing apostrophe in "whats", "hows", "wheres" and similar words is now ignored, and "temp" and "temps" mean temperature.

## [0.12.0-beta.2] - 2026-12-04

A test version for the beta channel: **questions are answered much faster on a large library.** Compose file unchanged.

### Changed
- **Fast search on big libraries.** With the complete Wikipedia (12 million passages) every question compared itself with every stored vector, which means reading 38 GB, about a minute, and the web
  page froze while it ran. Each vector now also has a copy one bit per number (32 times smaller, so it stays in memory); a question ranks those and re-checks only the best 300 against the exact vectors. On a
  sample of real vectors the top 10 matched the exhaustive search 98% of the time. An index made before this version is converted in the background after the update (a few minutes, resumes if
  interrupted; Settings reads the progress from `/api/kb/stats`), and searches use the exact vectors until it finishes. Library bundles you import get the copies too.
- Searching runs in worker threads, so the web page and the health check keep answering during a search, and a library count that took a moment is remembered for a few seconds.


## [0.12.0-beta.1] - 2026-12-02

A test version for the beta channel: **replies to a device a few feet away were being lost.** Compose file unchanged.

### Added
- **A one-click fix for lost replies at close range.** Messages from a phone to the node arrived reliably, but the node's replies back to it kept failing with "no acknowledgement
  after the retries", although the radios were a few feet apart. The node's radio was transmitting at 30 dBm, which overloads a nearby radio's receiver. When such failures have
  happened in the last day and the transmit power is above 10 dBm, the Radio and Radio settings pages show a banner with a button that lowers it to 10 dBm (the usual confirmed,
  copied-first radio settings change; it needs editing turned on). Raise it again before using the node at a distance. README and docs/MESHTASTIC.md explain the cause and the manual route.

### Changed
- **Documentation brought up to date with 0.11.0**: the README (settings paths now match the Settings tabs, commands, delivery and retries, password wording, new troubleshooting rows
  including how to recover a forgotten web password), ARCHITECTURE.md (the real message flow, new modules, delivery of a split answer), docs/MESHTASTIC.md, docs/UPDATING.md,
  docs/RELEASING.md (checking and rehearsing a release), docs/MIGRATING.md and ETHICS.md, plus the comments in the compose files and scripts. No behaviour changed.
- "No telemetry" in the README, ETHICS.md, ARCHITECTURE.md and the Settings footer now says "no usage tracking": the app sends nothing out, but it does store the mesh's own telemetry readings (battery, sensors, positions) on the node.
- The sample answers in the demo data and the Radio page's example reply now show the current `[src:Title]` tag instead of the old `[wp:Title]`.

## [0.11.0] - 2026-12-01

**Hover a source to read the passage it came from.** This is [0.11.0-beta.1] promoted to stable; the details are in its section below. In the Live Feed and the Recent list, each source in the
"from …" line shows the passage of the library the answer was drawn from (text, section, search score) when you hover it, and the Model page's Try-it box does the same. Nothing else changed
since 0.10.0. The compose file is unchanged: update the image from Settings → Updates (or let the node do it). Nodes on the beta channel move up to this release by themselves.

## [0.11.0-beta.1] - 2026-12-01

A test version for the beta channel: **hover a source to read the passage it came from.** Interface only, apart from keeping each passage's section. Compose file unchanged.

### Added
- **The passage behind each source.** In the Live Feed and the Recent list, each source in the "from …" line is underlined with dots; hover it (or tab to it in the Recent list) to see the passage
  of the library the answer was drawn from: its text, its section and its search score (a source with two passages shows both). The Try-it box on the Model page does the same.
  Older questions that were logged without a passage show the plain title.

## [0.10.0] - 2026-12-01

**Questions that compare things are researched, then reasoned.** This is [0.10.0-beta.1] promoted to stable after testing on a real node; the details are in its section below.
"Which one is smarter: a bird or a fish?" has no article of its own, so it is now looked up one topic at a time (up to four), the passages are weighed together by the model, and the reply is a
short reasoned conclusion tagged with the topics, such as `[src:bird & fish]`. Settings → General → Answers turns it off. Nothing else changed since 0.9.0. The compose file is unchanged: update
the image from Settings → Updates (or let the node do it). Nodes on the beta channel move up to this release by themselves.

## [0.10.0-beta.1] - 2026-12-01

A test version for the beta channel: **questions that compare things are researched, then reasoned.** Compose file unchanged.

### Added
- **"Which one is smarter: a bird or a fish?"** found nothing because no article answers it; there are articles on each. A question that compares things ("which is bigger, an elephant or a
  whale", "is a crow smarter than a dog", "bird vs fish", "compare birds and fish", "what is the difference between a crow and a raven", "who would win, a lion or a tiger?", up to four
  topics) is now looked up one topic at a time, with what is being compared turned into the noun an article would use ("smarter" becomes "intelligence"). The passages about every topic go
  to the model together, with an instruction to weigh them and give a short, reasoned conclusion, saying so when they do not settle it or when the library has nothing about one topic. The
  tag names the topics (`[src:bird & fish]`; `?source` lists the articles). If nothing is found for any topic the whole sentence is searched, and then the AI answers from memory, labelled
  as a guess and asked to weigh the topics too. Settings → Answers can turn it off; the Try-it box shows what was searched.

## [0.9.0] - 2026-12-01

**Safer, smarter and easier to run.** This is [0.9.0-beta.3] promoted to stable. It carries everything from [0.7.0-beta.1], [0.8.0-beta.1], [0.9.0-beta.1], [0.9.0-beta.2] and
[0.9.0-beta.3], described in full in the sections below. In short:

- **Better answers.** Questions asked the way people talk now find the right article (search words from the model, or fixed rules for about two dozen common emergencies such as "I broke
  my arm"); when the library has nothing, the AI answers from memory, labelled as a guess, also while indexing. Answers end with a source tag and `?source` lists the articles. Weather and
  environment questions ("how's the weather?") come from the nodes' own sensors.
- **Reliable delivery.** A split answer waits for each part to be delivered before sending the next, and an unacknowledged part is sent again (2 more times by default, one relay further each
  time). A failure to a node heard at an overloading signal says the radios are probably too close together.
- **Protection.** A spam guard (a "Slow down", then a timeout with a list, and a "Timeout over" message), prompt-injection defences with an adversarial test suite, and web interface
  security: security headers, Host and Origin checks, an optional password.
- **Easier to run.** A one-row top bar, right-click menus for nodes, old devices hidden on the map, a Modelfile prompt setting, a reference-only notice in `?help` and `?about`, and
  readable logs (`docker compose logs` now shows what the node decided).

Things to know after updating: retries and acknowledgement waits use more airtime and can hold the queue for up to about a minute per unacknowledged part (Radio → Replies sets them);
the web password, when you set one, is not encrypted over plain http. The compose file is unchanged: update the image from Settings → Updates (or let the node do it). Nodes on the beta
channel move up to this release by themselves.

## [0.9.0-beta.3] - 2026-12-01

A test version for the beta channel, from reading the first real logs: **acknowledgements that fail although the device is right next to the radio.** Compose file unchanged.

### Added
- **A failed delivery now says when the radios are too close.** In the logs, 12 of 54 messages to the two test devices got no acknowledgement; both had been heard at -7 to -26 dBm
  (normal links are -60 to -120), with a signal-to-noise ratio of only 6 dB, which is what an overloaded receiver looks like. When a delivery fails to a node whose last signal was stronger than
  -35 dBm, the Live Feed's failure text and the log now add the signal and "move them a few metres apart". Nothing about sending changed: this is a hint about a cause that software cannot fix.

## [0.9.0-beta.2] - 2026-12-01

A test version for the beta channel, from a test with two devices flooding the node. Compose file unchanged.

### Added
- **The sender is told when a timeout is over.** One direct message ("Timeout over. You can ask again, one question at a time.") when the time runs out, by a timer, even if they stay
  quiet, and also when you lift the timeout from the Limits page. Limits → Spam guard can turn it off. Until then, as before, every question, command and mesh question from that node is
  dropped, and anything it had waiting is discarded.
- **A log you can read.** The app's own log lines were invisible (Python shows only warnings by default), so `docker compose logs` showed almost nothing during the test. It now shows, at
  INFO: each message and what was decided (answered, queued, delayed, rate limited, timeout), each spam strike and timeout, every part sent (try number, hop limit, packet id), every
  acknowledgement or failure the radio reports, and each answer (parts, time, library / AI memory / not found). Never what anyone asked or answered. `LORAPEDIA_LOG_LEVEL` changes it.
- **Weather and environment questions come from the nodes' own sensors.** "How's the weather?", "is it cold outside?", "will it rain?", "env info", "air pressure" and more are answered
  from the temperature, humidity and pressure the nodes report (median of the nodes that reported in the last hour; if none did, the last 6 or 24 hours, and it says which), with the pressure
  trend over 3 hours ("pressure falling"). No model and no library are asked. Questions about another place ("weather in Paris") and general ones ("what is weather") still go to the library.
- **Right-click menus.** Right-click (or the Menu key / Shift+F10) a node in the Nodes list, on the Map, in the Messages list, on the Limits page, or the sender of a question in the
  Live Feed or Recent list: open its page, send it a message, show it on the map, trace the route, copy its id or name, open its limits, block or unblock it (on Limits also allow it, and lift
  its timeout). A question row can also copy the question or the answer. The menu moves with the arrow keys, closes on Escape, and stays out of the way when text is selected.
- **Old devices are hidden on the map by default**: the map shows nodes heard in the last 7 days; the "Heard within" list gained 30 days and 6 hours, your choice is remembered in the
  browser, and the map says how many older devices are hidden, with a link to show them.

## [0.9.0-beta.1] - 2026-12-01

A test version for the beta channel: **retries for parts of a split answer that nobody acknowledged.** Compose file unchanged.

### Added
- **Send again until the mesh hears it.** When a part of a split answer is not acknowledged in time, or delivery fails, LoRaPedia sends the same part again, by default up to 2 more times.
  Each try is allowed one more relay than the one before (the hop limit goes 3, 4, 5, never above 7) so a message that found no way through can reach further, and each try waits for its own
  acknowledgement after the usual pause. Only if every try is missed is the rest of the answer held for `?more`. A neighbour heard passing a part on counts as heard. The last part of a split
  answer is now waited for too (it is what a retry needs). Radio → Replies sets the number of retries (0 = never) and the extra hops per try. The Live Feed shows one delivery record per part,
  not one per try. Answers in a single message are never waited for or resent. Retries cost airtime, and if only the acknowledgement was lost the person receives a part twice.

## [0.8.0-beta.1] - 2026-12-01

A test version for the beta channel: **a better search for everyday questions, and the AI answers when the library has nothing.**

### Changed
- **A split answer waits for each part to be delivered.** Part 1 goes out, and part 2 is sent only after the radio reports part 1 delivered (and so on). If no acknowledgement
  arrives within the wait (60 s by default; Radio → Replies) or delivery fails, the remaining parts are held and a `?more` sends them, rather than spending airtime on someone out of
  range. A neighbour heard passing the message on counts as enough when the wait runs out. While it waits, other questions wait their turn. Off: Radio → Replies. The simulator never waits.
- **Questions asked the way people talk now find the right article.** "I broke my arm, what do I do?" shares almost no words with the *Fracture* or *First aid* articles. When the
  first search finds little (nothing, or only passages that share under half the question's words), or the model says the passages do not help, LoRaPedia gets a few
  encyclopedia search words ("fracture broken bone first aid splint treatment"), searches again, and answers from what that finds. For about two dozen common emergencies and survival
  questions (broken bones, choking, bleeding, burns, poisoning, not breathing, heart attack, stroke, snakebite, allergic reactions, cold, heat, seizures, sprains, infection, childbirth,
  clean water, fire) the words come from fixed rules (`quickwords.py`), used even when the first search found something that looks fine, because safety-tuned small models such as
  llama3.2:3b refuse exactly those questions when asked for search words (tested). Anything else asks the model. It happens at most once per question, costs one short
  model call and only when needed; a question that is already found well costs nothing extra. Settings → Answers → "Look again with better search words" turns it off, and the Try-it box
  on the Model page shows the words used. The search words only ever go to the search: they are cleaned and never used as instructions.
- **The AI's own answer now also comes while the library is still being indexed** (it used to say "Not found yet" then), after that second look found nothing. It is still marked
  `[AI memory - may be wrong]`, still keeps medical, legal and safety questions general, and Settings → Answers can turn it off, which brings back "Not found yet".

## [0.7.0-beta.1] - 2026-12-01

A test version for the beta channel: **where an answer came from, protection against spam and against prompt injection, a password for the web interface, a Modelfile
prompt, and a one-row top bar.** Compose file unchanged.

### Added
- **A source tag on radio answers**: a library answer ends with a short tag such as `[src:Quasar]`, and `?source` lists the articles of the last answer. On by default;
  Radio → Replies turns the tag off. The tag always fits: if the answer leaves no room, its last words give way.
- **A reference-only notice** in the `?help` reply, in a new `?about` reply, and in a box at the top of the README: not for emergencies or medical, legal or electrical decisions.
- **A spam guard.** A message that arrives before its sender's timer (the rate limit) has run out counts as probable spam; the first gets "Slow down", and five inside a minute put the
  sender on a **10 minute timeout**: one "Try again later, you're on timeout" notice, then silence, commands included, until it ends. The numbers are settings (Limits → Spam guard),
  and the **On timeout** tab on the Limits page lists everyone on a timeout, with the time left and a button to lift it. On by default. Timeouts are kept in memory only.
- **Protection against prompt injection.** The question, the retrieved passages and earlier questions are cleaned (hidden characters, chat-template markers, sentences that give the
  model orders) and put in marked data blocks with a random per-request code, with the instructions after them; a fixed security note is added to every system prompt, even an edited
  one; a question that orders the model about its instructions is refused without asking the model; and the model's output is stripped of links and markup, and a reply that repeats the
  prompt becomes "not found". 60+ adversarial tests (`backend/tests/test_safety.py`).
- **Web interface security.** Security headers (a Content-Security-Policy that allows only the page's own files, no framing, no sniffing); a Host check that refuses DNS-rebinding names;
  a same-origin check on every POST, PUT and DELETE and on the live-feed socket; and an **optional password** (Settings → Security; off by default) with a login page, sessions in
  an HttpOnly SameSite cookie, the password kept only as a salted scrypt hash, and a limit on wrong guesses. Settings → Security also lists extra names the page may be opened by.
- **A Modelfile prompt** (Model → Tuning and prompt → Modelfile): write only the prompt; `FROM <the chosen model>` is filled in. The button builds a real Ollama model
  (`lorapedia-<model>`) from it, and the node answers with that model. If the built model disappears, the node carries on with the base model and the same prompt.

### Changed
- **One-row top bar**: the sections sit beside the logo, the status readouts on the right, and the "Go to…" button is gone from the desktop bar (Ctrl+K and `/` still work).
- A question that arrives inside a sender's cooldown now gets "Slow down" instead of the "Queued" note (it is still queued or refused as before).
- The page's theme script moved to its own file (`/theme-init.js`) so the page can forbid inline scripts.

## [0.6.0] - 2026-11-30

**Moving a library between computers, a calmer and clearer interface, and a risk write-up.** This is [0.6.0-beta.4] promoted to stable after testing on a real node; the details
are in the beta sections below ([0.6.0-beta.1] to [0.6.0-beta.4]). Nothing about how questions are answered changed.

- **Export and import of the library** (Knowledge → Export and import): one `.tar` with the Wikipedia files you choose and, optionally, their finished search index, so another
  computer does not have to download and index again. The import reads the bundle's contents first, checks every file (sizes, checksums, that each is a real Wikipedia file, that the
  index is the shape LoRaPedia writes) and changes nothing if anything is wrong. A bundle holds no question, message, node or setting.
- **A visual pass so the interface looks less like a template**: flat ruled sections instead of identical boxes, one readout strip instead of rows of tiles, the Live Feed and Recent list
  as a dense log instead of chat bubbles, quieter charts with the selected line in amber, signal glyphs, map labels that no longer overlap, much less explanatory text, and amber only
  on actions that change something. Colours, themes and fonts are unchanged.
- **A new layout**: a top navbar with the sections (Overview, Mesh, Insights, Answers, Radio, Settings) and a sidebar that lists only the pages of the section you are in, against the left
  edge instead of a centred column. A phone still has one menu button.
- **ETHICS.md**: who could be harmed or misled, what data is kept and where it goes, what happens when the AI is wrong, how it could be misused or attacked, the safeguards that exist and
  what is still missing; checked against the code. Linked from the README.
- Fixes: figures that used an undefined font class, a stray scrollbar on tab strips, pages opening scrolled, "Go to…" ranking, "1 questions", the embedding model offered as a language
  model, and a stale test count in the README.

The compose file is unchanged: update the image from Settings → Updates (or let the node do it). Nodes on the beta channel move up to this release by themselves.

## [0.6.0-beta.4] - 2026-11-30

A test version for the beta channel: **a new page layout.** Interface only.

### Changed
- **A top navbar and a sidebar that follows it.** The top bar now carries the sections (Overview, Mesh, Insights, Answers, Radio, and Settings on the right); the sidebar lists only
  the pages of the section you are in, and changes when you pick another. A section reopens on the page you last used in it, and opening a page by address highlights its section.
  "Go to…" moved to the top bar.
- **The page is no longer a centred column.** The sidebar sits against the left edge with a rule beside it and the content starts next to it, so a wide screen no longer has an empty
  strip on the left and the sidebar floating in the middle.
- On a phone nothing changed: the menu button opens one list of every section and page.

### Fixed
- The Dashboard said "1 questions".

## [0.6.0-beta.3] - 2026-11-28

A test version for the beta channel: **the second part of the visual pass** (the first part is in 0.6.0-beta.2). Interface only; nothing about how LoRaPedia works changed.

### Changed
- **Wikipedia packages are a plain list**, not a grid of cards: name and description on the left, the download size and the space with the index on the right, and "start here" in
  amber on the recommended one. A package that does not fit on the disk says how much is needed in plain red text instead of a pill.
- **Telemetry and other time charts draw quiet grey lines**; the node you point at, or pick in the list under the chart, turns amber and comes to the front, and its latest value is
  read out. One line is always amber. (Eight rainbow lines are gone.)
- **The status bar says what each thing is doing** in small type where there is room: *Radio simulator / connected*, *Model ready / demo / not ready*, *Knowledge ready / demo / 42%*.
- **A signal glyph before every signal figure** on Nodes and Link quality (it was only on the Dashboard).
- **Map labels no longer overlap.** A label goes on the right of its dot, or the left if that is taken, and is left out if neither is free (the selected node and this radio are placed first).
- Charts (Trends, Link quality, Telemetry) scroll sideways on a phone instead of shrinking their labels to a few pixels; the Telemetry table scrolls instead of wrapping each cell onto three lines.

### Fixed
- Limits: the "Add" button no longer runs off the card on a phone, and an empty own-limit box says "none" (it showed "0", which looked like a limit of zero).
- A tab chosen earlier is scrolled into view in a long tab strip (Knowledge on a phone).
- Trends: "about 95 packets an hour" (false precision) is "about 95".

## [0.6.0-beta.2] - 2026-11-28

A test version for the beta channel: **a visual pass, so the interface looks less like a template.** The colours, the dark and paper themes, the amber
accent, the serif headings and the topographic background are unchanged; what changed is the shapes and the amount of explaining. Nothing
about how LoRaPedia works changed.

### Changed
- **Sections are no longer identical boxes.** A page is a sheet with ruled sections and plain headings; boxes are kept for things that are objects
  (a selected node, a result, a warning). Corners are squarer everywhere.
- **One readout strip instead of rows of tiles** on the Dashboard, Nodes, Knowledge and Link quality: label above, figure in mono, thin rules between.
- **The Live Feed and the Dashboard's Recent list are a log, not a chat.** One entry per question: time, sender, size, delivery, the question, and the
  answer with an amber rule beside it. No bubbles, no typing animation, no per-row pills (the sources are plain text; "demo data", "mesh data" and
  "from the model's memory" are plain notes). About twice as many fit on a screen.
- **The sidebar** marks the current page with an amber rule instead of a filled pill; group names are plain text.
- **Much less explaining.** Page subtitles are one short line (Settings has none), section hints say only what the title does not, and the
  "Blocking, allowing and daily limits" card on the Radio page (it only pointed at the Limits page) is gone. The "Good morning." greeting is gone: the page is called Dashboard.
- **Amber now means something.** Only actions that transmit, install or change the library or radio are amber; Ask, Run, Search, Open, Back up and Download are plain buttons, and a disabled amber button now looks disabled.
- Badges are small label-style tags. Empty states are one plain line with what to do, not a centred dashed box. The Model list and the Dashboard's setup reminder are flatter.
- One word for the same thing: the index holds **passages** (the Knowledge page said "chunks").

### Fixed
- Several figures used a font class that was never defined (Nodes, Link quality, Telemetry, Map, Traceroute) and so silently came out in the body font.
- A stray scrollbar showed on the right of every tab strip.
- A new page opened scrolled to wherever the last one was; it now opens at the top.
- "Go to…" (Ctrl+K): typing "tr" listed Dashboard before Traceroute; a page whose name starts with what you typed now comes first.
- The embedding model `nomic-embed-text` was offered in the language-model list; installed models were labelled "download"; the Trends legend said "Darker means more packets" though busier hours are brighter in the dark theme.
- Settings → Updates: "Install them automatically" showed as ticked on installs where it cannot apply; it is now greyed out.

## [0.6.0-beta.1] - 2026-11-28

A test version for the beta channel.

### Added
- **Export and import of the library.** *Knowledge → Export and import* saves the Wikipedia files you choose, and optionally the search index
  already built for them, as one `.tar` file, and adds such a bundle to another LoRaPedia: the download and the hours of indexing are done
  once. The import page reads the bundle's manifest first (before uploading anything), so it shows what is inside, what is already in the
  library (**Replace** is needed to overwrite it) and any problem, such as a search model that does not match the existing index, or too little
  disk space. Files are received as a stream (a multi-gigabyte bundle is never held in memory), checked (sizes, sha256 checksums, that each ZIM
  opens, that the index database is the shape LoRaPedia writes and holds nothing else) and only then put in place; the index rows are merged in
  a single transaction, so a failed import changes nothing. Names inside a bundle are never used as paths. A bundle carries no path from the
  computer that made it. Indexing must be stopped while either runs. An index can only be added to an index built with the same embedding model;
  a computer with an empty index takes the bundle's, and the page says when its *setting* differs. On a 200,000-passage index, export built its index
  part in about 10 seconds and import merged it in about 10.
- A library entry named with characters other than letters, digits, dots, dashes and underscores cannot be exported (the page says so).

### Changed
- Internal: `remove_zim` now shares its row-deletion code with the importer (`remove_zim_rows`), working on any connection to an index database.

## [0.5.0] - 2026-11-09

**Clear questions, now stable.** This is [0.5.0-beta.3] with nothing added: tested on a copy of a real node and promoted. It also carries what
0.4.1 released (indexing progress in the top bar, the libzim 4 fix); the two betas numbered 0.5.0-beta.1 and beta.2 were that code.

- **Clear… on the Dashboard and the Live Feed** deletes the questions logged in the last hour, 24 hours, 7 days or 30 days, or all of them,
  after telling you how many that is; a trash button deletes a single question. The text is overwritten in the log file, open pages drop it at
  once, and the node forgets its follow-up memory. Anyone who asked today gets today's questions back (their daily limit counts from the same
  log). **Backups taken earlier still hold the questions** until they are replaced or deleted (Settings → Updates and backups).

The compose file is unchanged: update the image from Settings → Updates (or let the node do it).

## [0.5.0-beta.3] - 2026-11-09

A test version for the beta channel.

### Added
- **Clear questions, like clearing browser history.** **Clear…** on the Dashboard (next to *Recent*) and on the Live Feed deletes the questions
  logged in the last hour, 24 hours, 7 days or 30 days, or all of them. It tells you how many that is before it deletes anything, and cannot be
  undone. A trash button on each question deletes just that one (on the Live Feed, open the row first; it asks "Delete it?" once more).
  Deleted questions disappear from every open page at once, and the text is overwritten in the log file (`secure_delete`, and the file is
  compacted), not just hidden. Because the follow-up memory and the daily limits are made from the same log, clearing also **makes the node forget
  its follow-up memory**, and **gives back today's questions** to anyone whose count included what was deleted. **Backups taken earlier still
  hold the questions** until they are replaced or deleted (Settings → Updates and backups); the dialog says so.
- Under the hood: `GET /api/queries/count`, `DELETE /api/queries?hours=N` or `?all=true`, `DELETE /api/queries/{id}`. They are DELETE requests so
  that a web page on another site cannot send one to your computer, and a request that does not say exactly how much to clear deletes nothing.

## [0.4.1] - 2026-10-29

A patch release: a better indexing display and a fix for fresh installs. It is the code of the two betas numbered 0.5.0-beta.1 and 0.5.0-beta.2,
released under a patch number because the change is small.

### Changed
- **Indexing progress is in the top bar.** While a Wikipedia file is being indexed, the Knowledge entry next to Radio and Model shows the
  percentage done (and "paused" if you paused it), on every page and on a phone too; hovering the dot also names the pass ("Pass 1 of 2").
  Before, the dot only turned amber and the number was on the Knowledge page. The Indexing tab on the Knowledge page carries the same
  percentage when you are looking at another tab, and the top bar now fits on one line on a phone.

### Fixed
- **Indexing failed on a new install built with libzim 4.0.0**, which renamed the call LoRaPedia used to read an article by position
  (`AttributeError: 'libzim.Archive' object has no attribute '_get_entry_by_id'`). It now uses whichever name the installed libzim has,
  and CI runs against the newest libzim, so a change like this shows up before a release. Images released before this (up to 0.4.0) contain
  libzim 3.13.1 and are not affected.

### If you tried the betas
0.5.0-beta.1 and 0.5.0-beta.2 are the same code and are superseded by this release. A node on one of them stays there (updates never go to a
lower number, and 0.5.0-beta.2 is higher than 0.4.1) until the 0.5.0 release; to come back to the stable line now, use **Settings → Updates →
Return to stable**.

## [0.5.0-beta.2] - 2026-10-29

A test version for the beta channel.

### Changed
- **Indexing progress is in the top bar.** While a Wikipedia file is being indexed, the Knowledge entry next to Radio and Model shows the
  percentage done (and "paused" if you paused it), on every page and on a phone too; hovering the dot also names the pass ("Pass 1 of 2").
  Before, the dot only turned amber and the number was on the Knowledge page. The top bar fits on one line on a phone.

## [0.5.0-beta.1] - 2026-10-29

A test version for the beta channel.

### Changed
- **The Indexing tab on the Knowledge page shows its progress from any tab.** Indexing moved to its own tab in 0.4.0, so starting it from the
  Library tab left no sign it was running. The tab now carries a badge: the percentage done while it runs, "paused", or "stopped" if it failed.

### Fixed
- **Indexing failed on a new install built with libzim 4.0.0**, which renamed the call LoRaPedia used to read an article by position
  (`AttributeError: 'libzim.Archive' object has no attribute '_get_entry_by_id'`). It now uses whichever name the installed libzim has,
  and CI runs against the newest libzim, so a change like this shows up before a release. Images released before this (up to 0.4.0) contain
  libzim 3.13.1 and are not affected.

## [0.4.0] - 2026-10-29

**Easier navigation and an optional street map, now stable.** This is [0.4.0-beta.1] with nothing added: tested on a real node and promoted.
See that section below for the details.

- The sidebar is grouped (Overview, Mesh, Insights, Answers, Radio), **Go to…** (`Ctrl+K`, `⌘K` or `/`) finds a page or a node, the phone gets a
  menu button, and Model, Radio and Knowledge are in tabs.
- **Street map**, optional and off by default: *Settings → Mesh and radio → Street map*, or the switch on the Map page. This server fetches
  OpenStreetMap pictures only for what you look at, keeps them, and the browser never contacts OpenStreetMap itself. OpenStreetMap can see this
  computer's address and which places were asked for; nothing about nodes is sent.

The compose file is unchanged: update the image from Settings → Updates (or let the node do it).

## [0.4.0-beta.1] - 2026-10-29

A test version for the beta channel: easier navigation, and an optional street map.

### Added
- **Street map (optional, off by default).** *Settings → Mesh and radio → Street map*, or the new *Street map* switch on the Map page (which
  explains first and asks), draws OpenStreetMap roads and towns behind the nodes, on the Map and on a traceroute. **This server**, never your
  browser, downloads each small picture once and keeps it in the data folder (up to 500 MB, refreshed after a month, *Delete saved pictures*
  empties it), so places you have looked at keep working offline. It fetches only what you are looking at (never in bulk), at most two at a
  time, with a User-Agent naming LoRaPedia, as OpenStreetMap's tile policy asks; the address is fixed (not a setting), a reply that is not a
  picture is thrown away, and without internet the map falls back to the plain grid with a notice. OpenStreetMap can see this computer's
  address and which places were asked for; nothing about nodes is sent. The credit "© OpenStreetMap contributors" is shown on the map. In the
  dark theme the pictures are darkened to fit.
- **Go to…** (`Ctrl+K`, `⌘K` or `/`, or the button above the sidebar / the magnifier on a phone): type a few letters to jump to a page, or to a
  node by its name or id.
- A **Mesh** card on the Dashboard (how many nodes, how many heard in the last hour).

### Changed
- **The sidebar is grouped** instead of one list of sixteen: Overview (Dashboard, Live Feed), Mesh (Nodes, Map, Messages, Traceroute), Insights
  (Link quality, Telemetry, Trends), Answers (Knowledge, Model, Limits), Radio (Connection, Radio settings), and Settings and the Setup guide
  at the bottom. It stays in view while a long page scrolls, every page has its own icon, each page shows its group above the title and the
  browser tab names the page.
- **On a phone** the menu is a button that opens the same grouped list, and the top bar fits on one line.
- **Long pages are in tabs**: Model (Models, Tuning and prompt, Try it), Radio (Connection, Replies) and Knowledge (Library, Indexing, Test a
  search), like Settings already was.
- Names agree everywhere: the status dots at the top say Radio, Model and Knowledge (they said LLM and Index), the Radio page is titled
  *Radio connection*, the Knowledge page *Knowledge*. The help text that pointed at the Radio page for blocking and allowing now points at Limits.

## [0.3.0] - 2026-10-28

**The MeshtasticLLM merge is finished and is now the stable release.** LoRaPedia remembers the mesh around it, answers questions about
it, and lets the operator talk to the mesh and tune the radio, while still answering questions by direct message only. Everything below
was tested as betas ([0.2.0-beta.1] to [0.3.0-beta.1]); each item has its details in those sections.

### Added
- **Mesh data and a Nodes page**: every node the radio hears (name, hardware, role, hops, signal, battery, sensors, position), kept in a
  separate `mesh.db` for 30 days by default (Settings → Mesh data; off if you like). Message content is never kept.
- **Map, Telemetry and Trends**: an offline map (no pictures fetched from the internet), sensor averages and history with a CSV export,
  and when the mesh is busiest. Temperature and distance units are settings.
- **Traceroute and Link quality**: on your click only, to one node at a time; signal against distance for directly heard nodes.
- **Mesh AI**: "how many nodes are around?", "which node has the lowest battery?" and the like are answered from what the radio has heard,
  by a plain-rule router with read-only lookups and **no language model**. Per-person follow-up memory (in RAM only, `?reset` clears it).
- **Messages and delivery tracking**: send a direct message to a node from the app, see for every answer whether it was delivered,
  passed on, not confirmed or failed, and a 30-minute chat window in which the AI stays quiet. A public post exists but is **off by
  default** and is a separate path the AI can never use.
- **Radio settings page**: read the radio's own settings; **changing them is off until you turn it on**, every change is checked,
  confirmed and preceded by a saved copy; set the radio's name and a fixed position. Passwords and keys are never shown or written.
- **Limits page**: a daily question limit per node, with a limit of its own for any node, plus block and allow lists.
- Long lists are paged, big pages are in tabs, and picking a node is a search box.

### Changed
- Updates read up to 100 releases and choose the highest version numerically (GitHub lists `beta.10` below `beta.2`). **To get the fixed
  updater, run `docker compose pull updater && docker compose up -d updater` once.**
- Block and allow lists moved from the Radio page to the Limits page.

### Fixed
- CSV exports can no longer run a stranger's text as a spreadsheet formula.
- A long answer from the model's own memory is continued over several messages instead of being cut off with "...".

### Upgrading from 0.1.x
The compose file is unchanged since 0.1.11: update the image from Settings → Updates (or let the node do it). Your settings, question
log and index are kept; a new `mesh.db` appears beside them. Nothing new is switched on that transmits: radio settings editing and
public posting are off, and traceroute and messages go out only when you ask.

## [0.3.0-beta.1] - 2026-10-28

A test version for the beta channel. **It replaces 0.2.0-beta.10, which no node could see.** Everything in beta.10 (per-node limits, the Limits
page, the end of the MeshtasticLLM merge) is here.

### Fixed
- **A beta numbered 10 or more was invisible to every update check.** GitHub lists releases in an order that compares `beta.10` as text, so
  `v0.2.0-beta.10` came out below `beta.2`, and the app and the updater each read only the newest five releases. They now read up to 100
  and choose the highest themselves, numerically. **Nodes running 0.2.0-beta.9 or older cannot see beta.10, and still read five**: that is
  why this release is numbered 0.3.0-beta.1 (it lists first). To get the fixed updater, run `docker compose pull updater && docker compose up
  -d updater` once. docs/RELEASING.md now says how to number betas.
- Tests only: every test that connects a radio now unsubscribes it when it ends (a leftover caused a flaky "Dead Listener called" on Python
  3.11 and 3.12).

## [0.2.0-beta.10] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 7. **This completes the merge.**

### Added (beta: the MeshtasticLLM merge, phase 7: per-node limits)
- **Limits page.** A **daily limit** of questions per node (Questions per node per day; 0 = none), with a number of its own for any node.
  A node that reaches its limit is told once ("Daily limit reached (N questions). Try again tomorrow.") and ignored until midnight. Commands
  never count; a question counts when it is accepted (even one held for its turn or one whose answer fails); one turned away as "busy" does
  not; the count survives a restart (it is read back from the question log). The page lists everyone the radio has heard or who has asked,
  with today's questions against the limit, in tabs (everyone, asked today, blocked, allowed, own limit), a search box and pages.
  Block / allow moved here from the Radio page, and a node you have not heard can be added by its id.

### Fixed
- Tests only: the checks that radios are closed after each test now track the exact radios a test creates (the earlier version failed on
  Python 3.11).

## [0.2.0-beta.9] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 6, and easier-to-use lists.

### Added (beta: the MeshtasticLLM merge, phase 6: Radio settings)
- **Radio settings page.** Look at what is stored on the radio itself (region, role, LoRa preset, hop limit, power, position, telemetry
  intervals and more) in tabs, with a search box to find a setting. **Changing is off until you turn it on** (Settings → Mesh and radio →
  Radio settings editor). Then every change is type- and range-checked against the radio's own definitions, shown with what could go wrong,
  confirmed, written in one transaction, and preceded by a saved copy you can restore (the newest 40 are kept; restoring a copy from another
  radio needs "Restore anyway"). Also the radio's name, and a **fixed position** for a radio with no GPS (it is shared with the mesh, and it
  lets the Map place the radio and link distances be worked out). Wi-Fi passwords, security keys, MQTT credentials and the Bluetooth PIN are
  never shown, copied or written. Not yet tried against a real radio's firmware.

### Changed
- **Long lists are paged, big pages are tabbed, and choosing a node is a search.** The Nodes, Live Feed, Telemetry readings, Traceroute
  history, Link quality, Radio node and Messages lists show a page at a time; Settings and Radio settings are split into tabs; and the
  node drop-downs (Traceroute, Messages) are replaced by a box where you type part of a name or id. Long choices on the Radio settings page
  (such as the region) are searchable too.

## [0.2.0-beta.8] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 5.

### Added (beta: the MeshtasticLLM merge, phase 5: Messages and delivery tracking)
- **Delivery tracking.** Every message sent over a real radio asks for an acknowledgement and the Live Feed shows what came back for each
  answer: Delivered (the other node confirmed it), Passed on (a neighbour repeated it), Sent, waiting, Not confirmed (nothing heard in 3
  minutes) or Failed with the reason the mesh gave. An answer in several parts is delivered only when every part was. Not yet checked
  against a real radio: matching the acknowledgements is tested with the library's packet shapes.
- **Messages page.** Write to a node yourself: a direct message to one node (never to everyone, never to this radio), with the delivery
  report. After you write to a node, what it sends back (unless it starts with `?` or `!wiki`) is kept on the page and the AI does not
  answer it, for 30 minutes (Settings → Messages; 0 = off; "End chat" closes it at once). Your messages are kept in `lorapedia.db` for the
  mesh-data retention period.
- **Public posts, off by default.** Settings → Messages → "Allow me to post to a public channel". When on, you can type a message, choose
  a channel, confirm, and post (once a minute, real radio only). The AI still can never post publicly: the post is a separate method that
  only the Messages page calls, tests read the source to check it, and the rule "LoRaPedia replies by direct message only" is unchanged.

### Fixed
- **A long answer from the AI's own memory was cut off with "..." at 200 bytes and never continued.** Guesses were limited to one message
  on purpose; they now continue over several messages like any answer, and one that comes out too long is rewritten once to fit instead of
  being cut mid-sentence. The warning stays at the start of the first part.

## [0.2.0-beta.7] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 4.

### Added (beta: the MeshtasticLLM merge, phase 4: Mesh AI)
- **Questions about the mesh.** "How many nodes are around?", "which node has the lowest battery?", "nearest router", "who was last heard?",
  "which nodes have gone quiet?", "temperature outside", "best links", "when is the mesh busiest?", "what's been happening on the mesh?",
  "tell me about node …", "battery history for …", "what time is it?" are answered from what the radio has heard. A plain-rule router
  picks one of a fixed menu of hand-written, read-only lookups; **no language model is involved**, so a node name chosen by a stranger can
  never act as an instruction, nothing can transmit or change anything, and what is not known is said so instead of guessed. The router
  needs mesh wording or a node that really exists ("what is the temperature of the sun" still goes to Wikipedia; checked against 1,400
  generic questions). Replies use a node's own name, never the private label or note you gave it, with control and invisible characters
  removed. Settings → Mesh AI turns it off.
- **Follow-up questions.** Each person's last three answered questions are remembered (in memory only: nothing on disk, nothing in a
  backup, nothing shared between people) so "and its population?" works after "what is the capital of Japan?". Forgotten after 24 hours
  idle (adjustable, 0 = off), on `?reset` / `?forget`, or at restart. Mesh answers and guesses from the model's memory are never remembered.
  Questions that depend on the date are given today's date.
- Live Feed marks mesh answers; the Model page's try-it box answers mesh questions too; Settings → Mesh AI shows how many people are
  being remembered and can forget them all.

## [0.2.0-beta.6] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 3.

### Added (beta: the MeshtasticLLM merge, phase 3)
- **Traceroute.** Pick a node and LoRaPedia asks the mesh which way a packet takes to it and back, with the signal at each hop, shown as
  two lists and on a map (solid there, dashed back, dotted across hops with no known position) and saved to a history. A traceroute
  transmits and every node on the path repeats the packet, so it is deliberately hard to do by accident: only on your click (never on a
  schedule, never from the AI), to one node (never to everyone, never to this radio, only a node already heard), one at a time, the same
  node at most once every 30 seconds, with a 60 second wait. Without a radio it makes up a route from known nodes and says so. The radio
  adapter has no way to send a traceroute to everyone.
- **Link quality.** For the nodes your radio hears directly (no relay): signal against distance with the weakest decodable signal marked,
  best and weakest links, the farthest one, and a table with average, worst and best signal, RSSI, packets, distance and last heard. The
  Map can overlay the same links, coloured by signal and thicker for nodes heard more often. Distances need this radio to have a known
  position.

## [0.2.0-beta.5] - 2026-10-28

A test version for the beta channel: the MeshtasticLLM merge, phase 2.

### Added (beta: the MeshtasticLLM merge, phase 2)
- **Map.** Every node with a known position drawn on a plain offline grid (Web Mercator) with latitude and longitude lines and a scale
  bar: drag to move, scroll or use the buttons to zoom, arrow keys to pan, search, filter by how recently a node was heard, optional
  movement trails, and a card with the node's details and its distance from this radio. No background picture, so nothing is fetched
  from the internet.
- **Telemetry.** Sensor averages around you (each node counted once however often it reports, impossible values already dropped), a
  history chart of battery, voltage, channel use, temperature, humidity, pressure or uptime for the nodes you choose, a table of the
  newest readings and a CSV export.
- **Trends.** When the mesh is busiest by hour of the day, a heat map of the last week, and how many relays packets passed through.
  Counts only. They say plainly when too little has been recorded to mean much yet.
- **Temperature (°C/°F) and distance (km/mi) settings**, used by the new pages and the Nodes page.

### Fixed
- **CSV exports could run a stranger's text as a spreadsheet formula.** Names and questions come from strangers, and a cell that starts
  with `=`, `+`, `-` or `@` is run by spreadsheet programs. The question-log export and the new telemetry export now mark such cells as
  plain text.
- A position copied from the radio's node list is now dated by when it was fixed, not by when LoRaPedia copied it.

## [0.2.0-beta.4] - 2026-10-28

A test version for the beta channel. It adds nothing of its own beyond [0.2.0-beta.3] and brings in [0.1.10] and [0.1.11] (below):
the Radio page explains why a USB radio will not connect, and **Return to stable** (Settings → Updates) gives a beta the way back to
the newest stable release. Needs the new updater container to use it: `docker compose pull updater && docker compose up -d updater`.

## [0.2.0-beta.3] - 2026-10-28

A test version for the beta channel. **It replaces 0.2.0-beta.2, which could not start with its own compose file** (see [0.1.9] below:
the compose file crash-looped the app). Nothing else is new; everything in beta.1 and beta.2 is here.

## [0.2.0-beta.2] - 2026-10-28

A test version for the beta channel. It adds nothing of its own beyond [0.2.0-beta.1] and brings in everything released as [0.1.8]
(below): a USB radio is found automatically in Docker, and LoRaPedia answers direct messages only, by construction.

## [0.2.0-beta.1] - 2026-10-28

A test version for the beta channel (Settings → Updates → Release channel → Beta). Stable installs never receive it.

### Added (beta: the MeshtasticLLM merge, phase 1)
- **The mesh database and a Nodes page.** The radio adapter now listens to every packet (not only text) and LoRaPedia remembers each
  node it hears in a separate `mesh.db`: name, hardware, role, hops (measured, not just reported), signal, battery and sensor
  readings, last position, plus per-hour packet, signal and hop counts and a position trail. Message content is never kept. The
  **Nodes** page lists them with search and filters, shows each node's history, and lets you add your own label and note.
  **Settings → Mesh data** turns recording off and sets how long history is kept (30 days by default). A made-up mesh can be loaded to
  try the page without a radio. Not yet verified on a real radio: parsing is tested against the library's packet shapes with fakes.

## [0.1.11] - 2026-10-28

### Added
- **Return to stable** (Settings → Updates, while you run a beta). Updates never go backwards, so a node that tried the beta channel
  could not get back to the stable release without editing files by hand. The button sets the channel to Stable, takes a backup of
  the settings and question log, and installs the newest stable release, signature-verified like any release. It is the only downgrade
  there is: the updater accepts it only from a node running `X.Y.Z-beta.N`, only to the newest stable release, and only for the exact
  request `{"channel": "stable", "leave_beta": true}`; a stable node is still never moved to an older release. Installs that cannot do
  it themselves are shown the commands, and an updater container too old to know about it is named as such. Needs the new updater
  image (`docker compose pull updater && docker compose up -d updater`).

## [0.1.10] - 2026-10-28

### Added
- **On Linux, the Radio page says why a USB radio will not connect, and what to type.** It looks at what is really there (the device
  files, which group owns them, their permissions, which groups this program is in) and tells the usual causes apart: no data cable or
  no device at all; not being in the device's group (with the right `usermod` command for the group this computer actually uses); a
  device file only root can open, or one its group cannot write to (with a ready-made udev rule); another program holding the port
  (ModemManager, the Meshtastic app or CLI); in Docker, a container that learned the device's group before the radio was plugged in
  (restart it) or that was started from an old compose file; and a radio that is reachable but does not answer. Commands can be copied.
  Nothing is shown on other systems or when you use a network or Bluetooth radio.

## [0.1.9] - 2026-10-28

### Fixed
- **The `docker-compose.yml` of 0.1.8 crash-looped the app.** It named an entrypoint to protect against an old image, and in Compose
  setting `entrypoint` also clears the image's own command, so the entrypoint ran with nothing to run (`setpriv: No program
  specified`) and the container restarted for ever. Nothing caught it because CI started the image with `docker run`, not through the
  compose file. The compose file now repeats the command, a lint rule and a test keep it equal to the Dockerfile's, and CI starts the
  app from `docker-compose.yml` itself (`scripts/compose_smoke.sh`): it must become healthy, run as uid 10001 and hold no
  capabilities. **If you fetched the compose file of 0.1.8, fetch this one.** Installs that kept an older compose file were not
  affected: the image alone still runs as before.

## [0.1.8] - 2026-10-28

### Changed
- **LoRaPedia can no longer reply in a public channel, by construction.** Direct messages only was already the default; it is now the
  only behaviour, not a setting. The "In a channel" and "Both" trigger modes and the channel selector are gone from the Radio page, and
  an older settings file that asks for them is ignored. The rule is enforced in four places, each with its own test that fails if that
  place is weakened: the message parser (a public message is never a question or command), the engine (it refuses to send for a public
  packet), the radio manager (a message with no addressee is refused) and the Meshtastic adapter (it has no way to broadcast).

### Changed
- **A USB radio is found automatically in Docker, whatever it is.** No device path or group number to look up, nothing to put in an
  override file: plug any Meshtastic radio into USB, before or after starting, and it is found again after a reset or a replug
  (even when it returns under another number). The compose file mounts the host's `/dev` read-only at `/hostdev`, allows only USB
  serial ports to be opened, and starts the container as root with just SETUID and SETGID; `docker/entrypoint.sh` reads the groups of
  the serial devices, becomes the unprivileged user (uid 10001) with those groups, drops every capability, and only then runs the
  app. The app never runs as root. A radio plugged in later whose group was not seen at start needs `docker compose restart
  lorapedia` once. **Existing installs get this by fetching the new `docker-compose.yml`** (the image alone, with an older compose
  file, runs as before). Update the image first (Settings → Updates), then use the new compose file: this compose file names the entrypoint, so an older image fails to start instead of silently running as root. Untested: rootless Docker and Podman.

## [0.1.7] - 2026-10-28

### Fixed
- **Updating to a beta with an old updater container looked like nothing happened.** An updater from before the beta channel ignores
  the request and answers "Already on the newest release". The Updates card now says the updater is too old and shows the two
  commands that fix it (`docker compose pull updater && docker compose up -d updater`).

## [0.1.6] - 2026-10-28

### Added
- **A beta update channel** (Settings → Updates → Release channel). Beta nodes also receive test versions (`vX.Y.Z-beta.N`) built
  from the new `beta` branch, signed and verified exactly like releases; stable nodes never see them. Only that exact tag form is
  accepted, a beta sorts below the release it leads to, and leaving the channel never downgrades. The release workflow now lets a
  `-beta.N` tag be cut from `beta`; stable tags still must be on `main`. See docs/UPDATING.md and docs/RELEASING.md.

## [0.1.5] - 2026-10-28

### Added
- **Backups from the web interface** (Settings → Backups): back up now, a daily automatic backup (newest seven kept), download,
  add a backup file from another machine, and restore. A backup holds the settings and the question log (not Wikipedia or its
  index). Every file is verified before it is kept or restored, and a restore first saves what it replaces, so it can be undone.
  The backups the updater takes before an update appear in the same list.
- **`?ping`**: a range test. It replies with how the sender's message reached the node (direct, or the number of relays and the last
  hop's signal): SNR and RSSI. It needs no model and no library.

### Changed
- **No `[wp:Title]` source tag in replies over the radio.** It cost airtime for something only the person running the node needs.
  The Live Feed and the "try it" box still show the sources, and the one that best supports the answer is now listed first (the old
  tag took the top search hit, which for "capital of France" was Île-de-France, not Paris). The "Add a source tag" setting is gone.

## [0.1.4] - 2026-10-28

### Changed
- The README states that the project was generated by AI under the direction of a human.

### Fixed
- **"What is the capital of Japan?" found no answer in Wikipedia.** The four passages sent to the model were Nagoya, Hiroshima,
  Nagasaki and Sendai (each "the capital of" a prefecture in Japan), so the node fell back to the model's own memory. Retrieval now
  looks 60 deep per signal instead of 20 and boosts the article named by the subject of an "attribute of subject" question. On 94
  such questions against the real 49,864-article index, the answer reaches the model for 92 (was 89), and the capital of Japan
  now comes from the library. Search time is unchanged.

## [0.1.3] - 2026-10-28

### Added
- Moving a `./run.sh` install into Docker: `scripts/migrate-to-docker.sh` copies the data folder into the compose volume (the
  source is never changed) and fixes what points at the old machine (the library's absolute file paths and a saved `localhost`
  Ollama address). See `docs/MIGRATING.md`.
- `docker-compose.override.example.yml`: machine-specific settings (USB radio, GPU, port) go in `docker-compose.override.yml`, which
  git ignores.

### Changed
- The compose file sets `OLLAMA_CONTEXT_LENGTH=4096` (the 3B model then needs about 2.4 GB of GPU memory instead of about 4 GB, so
  both models fit a 4 GB card) and keeps the GPU kernel cache in the models volume (the first answer after the Ollama container is
  recreated took about 2 minutes; with the cache it takes seconds). Existing installs get this by fetching the new compose file.

### Fixed
- **The updater ignored `docker-compose.override.yml`.** It names the compose file explicitly, which stops Compose from loading the
  override, so an automatic update would have silently dropped a USB radio mapping or GPU setting kept there. It now includes the
  override (for the switch and for the roll-back).

## [0.1.2] - 2026-10-26

### Fixed
- **Automatic updates stopped at signature verification.** cosign must cache Sigstore's trust root, and the updater's root
  filesystem is read-only, so it failed with "read-only file system" before it could verify anything. Its cache now lives in the
  updater's state volume (`TUF_ROOT=/state/tuf`) and `HOME=/tmp`. The updater failed *safe*: nothing was installed and the app
  kept running. Found by performing a real 0.1.0 to 0.1.1 update. CI now runs cosign under the same read-only flags.

### Upgrading from 0.1.1
The updater image changed. Once, run `docker compose pull updater && docker compose up -d updater`. From then on updates are automatic.

## [0.1.1] - 2026-10-26

### Fixed
- **Automatic updates failed at the switch step on a real Docker install.** The updater runs as root with every capability dropped,
  so it could not write the new image into `.env` in a folder owned by you. It now has exactly two capabilities back
  (`DAC_OVERRIDE` to write there, `CHOWN` to hand the file back to you), and the new `.env` keeps its owner and permissions.
  Found by running the 0.1.0 images against a real Docker daemon.
- A leftover `.env.tmp` from an interrupted update could block every later update. It is now replaced, and removed on failure.

### Upgrading from 0.1.0
The compose file is yours, so an update cannot change it. Once, fetch the new `docker-compose.yml` (`git pull`, or download it from
this release) and run `docker compose pull updater && docker compose up -d updater`. From then on updates are automatic.

## [0.1.0] - 2026-10-26

First release.

### Added
- Answers questions sent over a Meshtastic mesh as direct messages, from a local offline copy of Wikipedia, using a local
  language model (Ollama). Replies are fitted to the message size limit by UTF-8 **bytes** (default 200), optionally as
  numbered parts `(1/3)` up to an admin-set maximum.
- Retrieval: Kiwix ZIM reader, resumable two-pass indexing (every article's opening first, then the rest), hybrid
  keyword + vector search with rank fusion and reranking.
- One-click Wikipedia packages (Quick Reference, Popular Articles, Complete) that download, add to the library and index.
- Questions that arrive inside a node's cooldown are queued and answered in order instead of rejected.
- When the library has nothing, answers from the model's own memory, always prefixed `[AI memory - may be wrong]`.
- Real radio over USB, network or Bluetooth, with a built-in simulator and automatic fallback.
- Web interface: setup wizard, dashboard, live feed, knowledge base, model, radio and settings pages; light and dark themes.
- Docker image and Compose file (with Ollama), and a `run.sh` script for running without Docker.
- Update checks against this repository's GitHub releases, with automatic, verified, roll-back-on-failure updates for Docker
  installs; Wikipedia packages keep themselves up to date when the computer is online.

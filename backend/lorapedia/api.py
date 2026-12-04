"""FastAPI app: settings, simulator, knowledge base, query log, and a WebSocket feed for the UI."""

import asyncio
import logging
import os
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import ClientDisconnect
from starlette.background import BackgroundTask
from pydantic import BaseModel

from . import __version__, demo, fitter, system
from .download import Downloader, DownloadError, fetch_catalog
from .embed import EmbedError
from .ollama import PullManager, create_model, delete_model, list_models, modelfile_name, native_base
from . import bundle as library_bundle
from . import packages

from .backups import MAX_UPLOAD_BYTES, BackupError, BackupService
from .config import Settings
from .logs import setup_logging
from . import safety
from .webguard import MAX_PASSWORD, MIN_PASSWORD, SESSION_COOKIE, Auth, WebGuard, clear_cookie_header, cookie_header, is_loopback
from .embed import Embedder, HashEmbedder, OllamaEmbedder
from .engine import Engine
from .index import Index, Indexer
from .llm.base import MockLLM
from .mesh import sim as mesh_sim
from .meshask import MeshAsker
from .maptiles import ATTRIBUTION, TileCache, TileError
from .messaging import PUBLIC_GAP_S, MessageError, Messenger
from .radio.config import ConfigError, RadioConfig
from .mesh.service import MeshService, distance_km
from .mesh.observe import csv_cell
from .mesh.store import METRICS as MESH_METRICS
from .mesh.traceroute import Busy, TracerouteError, TracerouteService
from .mesh.store import MeshStore, NODE_ID_RE, NoteError
from .llm.openai_compat import OpenAICompatLLM
from .radio.base import Packet
from .radio.manager import RadioManager
from .radio.meshtastic_radio import RadioError
from .retrieval.hybrid import RoutingRetriever
from .sample import make_sample_zim
from .store import Store
from .updates import UpdateError, UpdateService
from .wikipedia_updates import WikipediaUpdater, edition
from .zim import ZimReader


class SimMessage(BaseModel):
    sender_id: str = "!sim00001"
    sender_name: str = "SIM"
    text: str
    is_dm: bool = True
    channel: int = 0


class ImportZim(BaseModel):
    path: str


class RadioTest(BaseModel):
    to: str  # a node id the radio has heard, e.g. "!a1b2c3d4"
    text: str


class NodeToggle(BaseModel):
    on: bool = True


class PullRequest(BaseModel):
    tag: str


class DirectMessage(BaseModel):
    node_id: str
    text: str


class ConfigChanges(BaseModel):
    changes: dict


class RestoreRequest(BaseModel):
    force: bool = False


class OwnerNames(BaseModel):
    long_name: str
    short_name: str


class FixedPosition(BaseModel):
    lat: float
    lon: float
    alt: float = 0


class PublicPost(BaseModel):
    text: str
    channel: int = 0
    confirm: bool = False


class ModelfileBody(BaseModel):
    prompt: str = ""


class TryRequest(BaseModel):
    question: str
    system_prompt: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


class InstallRequest(BaseModel):
    replace: bool = False  # also remove other installed Wikipedia packages once this one is ready


class DownloadRequest(BaseModel):
    url: str


class IndexStart(BaseModel):
    zim: str
    max_articles: int | None = None  # e.g. 100000 for "top 100k articles" (ignored in fast mode)
    lead_only: bool = False
    mode: str = "fast"  # "fast": opening chunk of every article first, then the rest. "all": article by article


TOO_CLOSE_DBM = -35  # a LoRa signal stronger than this (normal links are -60 to -120) overloads the receiver
CLOSE_RANGE_DBM = 10  # the transmit power offered for working close to other radios (the radio's own default is far higher)
log = logging.getLogger(__name__)
_NON_RADIO_OPTIONS = {"http_transport", "github_transport", "updater_transport", "environ"}


def create_app(data_dir: str | None = None, *, llm=None, embedder: Embedder | None = None,
               radio_options: dict | None = None) -> FastAPI:
    """`llm` / `embedder` / `radio_options` override the configured backends (used by tests and demos)."""
    setup_logging()
    data = Path(data_dir or os.environ.get("LORAPEDIA_DATA", "data"))
    (data / "zim").mkdir(parents=True, exist_ok=True)
    library_bundle.cleanup_stale(data)  # temporary folders of an export or import that never finished
    store = Store(data / "lorapedia.db")
    index = Index(data / "index.db")
    state = {"settings": store.load_settings()}
    sockets: set[WebSocket] = set()
    static = Path(os.environ.get("LORAPEDIA_STATIC") or Path(__file__).resolve().parents[2] / "frontend" / "dist")
    ui_dir = static if (static / "index.html").exists() else None

    def settings() -> Settings:
        return state["settings"]

    def current_embedder() -> Embedder:
        if embedder:
            return embedder
        s = settings()
        return HashEmbedder() if s.embed_backend == "hash" else OllamaEmbedder(s.embed_base_url, s.embed_model)

    class _ConfiguredLLM:
        """Picks the backend per call so a UI settings change applies without a restart."""

        def __init__(self) -> None:
            self.real, self.mock = OpenAICompatLLM(settings), MockLLM()

        async def generate(self, system, user, *, temperature, max_tokens):
            backend = llm or (self.mock if settings().llm_backend == "mock" else self.real)
            return await backend.generate(system, user, temperature=temperature, max_tokens=max_tokens)

    configured_llm = _ConfiguredLLM()

    async def broadcast(event: dict) -> None:
        if event.get("type") in ("query", "rx"):
            updates.touch()  # an update waits until the node has been quiet for a while
        for ws in list(sockets):
            try:
                await ws.send_json(event)
            except Exception:
                sockets.discard(ws)

    retriever = RoutingRetriever(index, current_embedder)
    engine: Engine  # created below; the radio manager submits received packets to it
    mesh_store = MeshStore(data / "mesh.db")
    tiles = TileCache(data / "tiles")
    mesh = MeshService(mesh_store, settings, radio_nodes=lambda: radio.nodes(), my_id=lambda: radio.node_id)
    def too_close_hint(packet_id: int, detail: str | None) -> str | None:
        """A failed delivery to a node heard at an extremely strong signal usually means the two radios are overloading each other (touching, or a metre apart):
        the receiver cannot decode well, so acknowledgements are lost although the node is right there. Say so, with its numbers, where the failure is shown."""
        to = store.delivery_states([packet_id]).get(packet_id, {}).get("to")
        node = next((n for n in mesh_store.nodes() if n["node_id"] == to), None) if to else None
        rssi = node.get("rssi") if node else None
        if rssi is None or rssi < TOO_CLOSE_DBM:
            return detail
        note = f"its signal here was {rssi:.0f} dBm, so strong that the radios may be overloading each other: move them a few metres apart"
        log.info("delivery to %s failed; %s", to, note)
        return f"{detail}; {note}" if detail else note

    def on_delivery(packet_id: int, state: str, detail: str | None) -> None:
        """The radio learned what became of a message we sent (on the event loop): record it and tell the open pages."""
        engine.delivery_changed(packet_id, state)  # a held-up answer can send its next part
        if state == "failed":
            detail = too_close_hint(packet_id, detail)
        if store.delivery_update(packet_id, state, detail):
            asyncio.ensure_future(broadcast({"type": "delivery", "packet_id": packet_id, "state": state, "detail": detail}))

    radio = RadioManager(settings=settings, submit=lambda pkt: engine.submit(pkt), emit=broadcast, on_mesh=mesh.on_packet, on_delivery=on_delivery,
                         **{k: v for k, v in (radio_options or {}).items() if k not in _NON_RADIO_OPTIONS})
    engine = Engine(settings=settings, radio=radio, sim_radio=radio.sim, llm=configured_llm,
                    retriever=retriever, store=store, emit=broadcast, library_state=index.library_state,
                    mesh_ask=MeshAsker(mesh, settings), operator=lambda pkt, s: messenger.intercept(pkt, s))
    messenger = Messenger(radio=radio, store=store, settings=settings, emit=broadcast)  # what the operator types: never reachable by the AI
    radio_config = RadioConfig(node=lambda: radio.local_node(), store=store, enabled=lambda: settings().operator_radio_config,
                               radio_id=lambda: radio.node_id if radio.active == "meshtastic" else None)  # the Radio settings page: never reachable by the AI
    indexer = Indexer(index, current_embedder())

    def register_zim(path: Path) -> dict:
        try:
            reader = ZimReader(str(path))
            title = reader.metadata("Title", path.stem)
            index.add_zim(path.name, str(path.resolve()), title, reader.entry_count, reader.estimate_articles())
        except Exception as exc:
            raise HTTPException(400, f"'{path}' is not a readable ZIM file ({exc.__class__.__name__}).") from exc
        return index.get_zim(path.name)

    for zim_file in sorted((data / "zim").glob("*.zim")):  # auto-register anything dropped in data/zim
        if not index.get_zim(zim_file.name):
            register_zim(zim_file)

    installs: dict[str, dict] = {}  # filename -> {"package": id, "replace": [library names to drop when ready]}

    async def on_download_done(path: Path) -> None:
        register_zim(path)
        if path.name in installs:  # a one-click package: index it straight away
            asyncio.create_task(finish_install(path.name))

    def retire(names: list[str]) -> None:
        """Drop library entries and their index rows. Delete a file only if it is a Wikipedia package that
        LoRaPedia downloaded into its own zim folder; anything else (sample, the user's files) is kept."""
        for old in names:
            zim = index.get_zim(old)
            if not zim:
                continue
            index.remove_zim(old)
            old_path = Path(zim["path"])
            if packages.package_for_filename(old) and old_path.parent == (data / "zim").resolve() and old_path.exists():
                old_path.unlink()

    async def finish_install(name: str) -> None:
        """Index a freshly downloaded package, then retire what it replaces."""
        try:
            while indexer.progress.state in ("running", "paused"):  # one indexing job at a time
                await asyncio.sleep(1)
            indexer.embedder = current_embedder()
            old = installs[name]["replace"]
            # One vector table holds one embedder's vectors, so an index built differently must go first.
            rebuild = index.embedder_name() not in (None, indexer.embedder.name)
            if rebuild:
                retire(old)
            indexer.start(name, max_articles=None, lead_only=False, mode="fast")
            await indexer.wait()
            if indexer.progress.state == "done" and not rebuild:
                retire(old)  # keep the old package serving until the new one is fully ready
        except Exception:
            logging.getLogger(__name__).exception("finishing install of %s failed", name)

    downloader = Downloader(data / "zim", on_done=on_download_done, transport=(radio_options or {}).get("http_transport"))
    pulls = PullManager(transport=(radio_options or {}).get("http_transport"))

    def busy_reason() -> str | None:
        """Why an automatic update must wait (None = the node is quiet)."""
        if engine.pending_count:
            return "questions are waiting to be answered"
        if indexer.progress.state in ("running", "paused"):
            return "the Wikipedia index is being built"
        if any(j.state == "running" for j in downloader.jobs.values()):
            return "a download is running"
        if any(j["state"] == "running" for j in pulls.jobs.values()):
            return "a model is being downloaded"
        return None

    opts = radio_options or {}
    updates = UpdateService(store=store, settings=settings, data_dir=data, busy=busy_reason,
                            transport=opts.get("github_transport"), updater_transport=opts.get("updater_transport"),
                            environ=opts.get("environ"))

    backups = BackupService(store, data, settings)
    wiki_updates = WikipediaUpdater(
        store=store, settings=settings, list_zims=index.list_zims, quiet=updates.idle_reason,
        install=lambda *a, **k: install_package(*a, **k),  # defined below; resolved when called
        transport=opts.get("http_transport"))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = asyncio.create_task(engine.run_worker())
        radio.start()
        updates.start()
        wiki_updates.start()
        backups.start()
        mesh.start()
        index.start_bits_build()  # an index made before the compact vector copies existed is converted in the background
        yield
        indexer.stop()
        await asyncio.to_thread(index.stop_bits_build)
        worker.cancel()
        updates.stop()
        wiki_updates.stop()
        backups.stop()
        await radio.stop()
        await mesh.stop()

    app = FastAPI(title="LoRaPedia", lifespan=lifespan)
    app.state.engine, app.state.index, app.state.indexer, app.state.radio, app.state.updates = engine, index, indexer, radio, updates
    app.state.wiki_updates = wiki_updates
    app.state.mesh, app.state.mesh_store = mesh, mesh_store
    app.state.tiles = tiles  # a test swaps in one with a fake network
    auth = app.state.auth = Auth(store)
    app.add_middleware(WebGuard, auth=auth, extra_hosts=lambda: settings().allowed_hosts)  # headers, Host and Origin checks, the optional password

    # ---- the optional password ----------------------------------------------------------

    class LoginBody(BaseModel):
        password: str = ""

    class PasswordBody(BaseModel):
        current: str = ""
        new: str = ""

    def secure(request: Request) -> bool:
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"

    def who(request: Request) -> str:
        return request.client.host if request.client else "?"

    def check_wait(request: Request) -> None:
        wait = auth.wait(who(request))
        if wait:
            raise HTTPException(429, f"Too many wrong passwords. Try again in {wait} seconds.", headers={"Retry-After": str(wait)})

    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        # "exposed": this page was opened by a name other than localhost, so other devices can reach it: worth a warning when there is no password.
        return {"required": auth.required, "authenticated": auth.valid(request.cookies.get(SESSION_COOKIE)),
                "exposed": not is_loopback(request.headers.get("host", ""))}

    @app.post("/api/auth/login")
    async def auth_login(body: LoginBody, request: Request, response: Response):
        check_wait(request)
        if not auth.required:
            return {"ok": True}
        if not await asyncio.to_thread(auth.verify, body.password):
            auth.note_failure(who(request))
            raise HTTPException(401, "Wrong password.")
        auth.note_success(who(request))
        response.headers.append("set-cookie", cookie_header(auth.start_session(), secure(request)))
        return {"ok": True}

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request, response: Response):
        auth.end_session(request.cookies.get(SESSION_COOKIE))
        response.headers.append("set-cookie", clear_cookie_header(secure(request)))
        return {"ok": True}

    @app.put("/api/auth/password")
    async def auth_password(body: PasswordBody, request: Request, response: Response):
        """Set, change or (an empty new password) remove the web password. Changing it needs the current one."""
        if auth.required:
            check_wait(request)
            if not await asyncio.to_thread(auth.verify, body.current):
                auth.note_failure(who(request))
                raise HTTPException(403, "The current password is wrong.")
        if body.new and not MIN_PASSWORD <= len(body.new) <= MAX_PASSWORD:
            raise HTTPException(400, f"Use a password of {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
        await asyncio.to_thread(auth.set_password, body.new)
        if body.new:  # everyone else is logged out; the person who set it stays in
            response.headers.append("set-cookie", cookie_header(auth.start_session(), secure(request)))
        else:
            response.headers.append("set-cookie", clear_cookie_header(secure(request)))
        return {"required": bool(body.new)}

    # ---- status / settings --------------------------------------------------------------

    @app.get("/api/health")
    async def health():
        return {"radio": radio.active, "queue": engine.pending_count, "knowledge_base": retriever.mode,
                "indexing": indexer.progress.state, **store.today_stats()}

    @app.get("/api/llm/status")
    async def llm_status():
        if llm or settings().llm_backend == "mock":
            return {"ok": True, "detail": "mock"}
        return await configured_llm.real.status()

    @app.get("/api/settings")
    async def get_settings() -> Settings:
        return settings()

    @app.put("/api/settings")
    async def put_settings(new: Settings) -> Settings:
        state["settings"] = new
        store.save_settings(new)
        radio.wake()  # connection settings may have changed
        return new

    # ---- radio --------------------------------------------------------------------------

    @app.get("/api/radio/status")
    async def radio_status():
        return radio.status()

    @app.post("/api/radio/retry")
    async def radio_retry():
        """The toast's [Retry] button: reconnect now and report what happened."""
        return await radio.retry()

    @app.post("/api/radio/use-simulator")
    async def radio_use_simulator():
        """The toast's [Use simulator] button."""
        put = settings().model_copy(update={"radio_method": "simulator", "radio_address": ""})
        state["settings"] = put
        store.save_settings(put)
        return await radio.retry()

    @app.post("/api/radio/test-send")
    async def radio_test_send(body: RadioTest):
        """Send one direct message to a known node, to prove the radio can transmit. Never broadcasts."""
        if radio.active != "meshtastic":
            raise HTTPException(400, "No real radio is connected, so there is nothing to transmit with.")
        if body.to not in {n["id"] for n in radio.nodes()} or body.to == radio.node_id:
            raise HTTPException(400, "Pick another node this radio has heard (see the Nodes page).")
        s = settings()
        if fitter.byte_len(body.text) > s.byte_limit:
            raise HTTPException(400, f"That is {fitter.byte_len(body.text)} bytes; the limit is {s.byte_limit}.")
        try:
            await radio.send_text(body.text, body.to, 0, s.hop_limit)
        except RadioError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"sent": True, "to": body.to, "bytes": fitter.byte_len(body.text)}

    @app.get("/api/radio/ports")
    async def radio_ports():
        return {"serial": radio.ports()}

    @app.get("/api/radio/ble-scan")
    async def radio_ble_scan():
        try:
            from bleak import BleakScanner
            found = await BleakScanner.discover(timeout=5.0)
        except Exception as exc:
            raise HTTPException(503, f"Bluetooth scan failed ({exc.__class__.__name__}). Is Bluetooth on?") from exc
        return [{"name": d.name, "address": d.address} for d in found if d.name]

    @app.get("/api/limits")
    async def limits():
        """Who has asked (and may ask) how much: everyone known to the mesh or the question log, with today's count and their limit."""
        s, now = settings(), time.time()
        t = time.localtime(now)
        stats = {r["sender_id"]: r for r in store.sender_stats(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)))}
        known = {r["id"]: r for r in mesh.rows() if not r["us"]}
        accepted = engine.quota_today()  # includes questions accepted but not (yet) logged, such as one still being answered
        timeouts = {t["id"]: t["seconds_left"] for t in engine.timeouts()}
        strikes = engine.strike_counts(s.spam_window_s)
        ids = set(known) | set(accepted) | set(stats) | set(s.allowlist) | set(s.blocklist) | set(s.node_daily_limits) | set(timeouts) | set(strikes)
        rows = []
        for node in ids:
            m, q = known.get(node), stats.get(node)
            rows.append({"id": node, "name": (m and m["display"]) or (q and q["name"]) or node, "last_heard": m["last_heard"] if m else None,
                         "asked_today": max(q["today"] if q else 0, accepted.get(node, 0)), "asked_total": q["total"] if q else 0, "last_asked": q["last_ts"] if q else None,
                         "custom_cap": s.node_daily_limits.get(node), "cap": s.daily_cap(node), "blocked": node in s.blocklist, "allowed": node in s.allowlist,
                         "strikes": strikes.get(node, 0), "timeout_left": timeouts.get(node)})
        rows.sort(key=lambda r: (-(r["asked_today"]), -(r["last_asked"] or 0), -(r["last_heard"] or 0), r["name"].lower()))
        return {"default_cap": s.daily_limit_default, "allowlist_active": bool(s.allowlist), "nodes": rows}

    @app.get("/api/limits/timeouts")
    async def limits_timeouts():
        return {"timeouts": engine.timeouts()}

    @app.delete("/api/limits/timeouts/{node_id}")
    async def limits_timeout_clear(node_id: str):
        if not engine.clear_timeout(node_id):
            raise HTTPException(404, "That node is not on a timeout.")
        return {"cleared": node_id}

    @app.get("/api/radio/channels")
    async def radio_channels():
        return radio.channels()

    @app.get("/api/radio/nodes")
    async def radio_nodes():
        s = settings()
        return [{**n, "blocked": n["id"] in s.blocklist, "allowed": n["id"] in s.allowlist} for n in radio.nodes()]

    @app.post("/api/radio/nodes/{node_id}/{which}")
    async def radio_node_list(node_id: str, which: str, body: NodeToggle):
        """Add/remove a node from the blocklist or allowlist (node ids look like !a1b2c3d4)."""
        if which not in ("block", "allow"):
            raise HTTPException(404, "Use 'block' or 'allow'.")
        field = "blocklist" if which == "block" else "allowlist"
        current = [n for n in getattr(settings(), field) if n != node_id]
        new = settings().model_copy(update={field: current + [node_id] if body.on else current})
        state["settings"] = new
        store.save_settings(new)
        return {field: getattr(new, field)}

    # ---- simulator / log ----------------------------------------------------------------

    @app.post("/api/simulator/send")
    async def simulate(msg: SimMessage):
        return {"outcome": await engine.submit(Packet(**msg.model_dump(), simulated=True))}

    @app.get("/api/simulator/outbox")
    async def outbox():
        return [vars(s) for s in radio.sim.sent[-50:]]

    @app.get("/api/queries")
    async def queries(limit: int = 50):
        return store.recent_queries(limit)

    # Clearing the log, like clearing browser history: the last N hours, or everything. DELETE on purpose: a web page on another site
    # cannot send one to this computer (the browser asks first, and this server answers no).
    def clear_range(hours: float | None, everything: bool) -> float | None:
        if everything == (hours is not None):
            raise HTTPException(400, "Say how much to clear: hours=N (the last N hours) or all=true, not both and not neither.")
        if hours is None:
            return None
        if not 0 < hours <= 24 * 3650:
            raise HTTPException(400, "hours must be more than 0 and at most ten years.")
        return time.time() - hours * 3600

    @app.get("/api/queries/count")
    async def queries_count(hours: float | None = None, all: bool = False):
        """How many questions a clear of the same range would delete (so the page can say so before it does)."""
        return {"count": await asyncio.to_thread(store.count_queries, clear_range(hours, all))}

    @app.delete("/api/queries")
    async def queries_clear(hours: float | None = None, all: bool = False):
        since = clear_range(hours, all)
        result = await asyncio.to_thread(store.delete_queries, since)
        if result["deleted"]:
            engine.memory.clear()  # the follow-up memory is made of these questions
            if result["newest"] >= engine.midnight():
                engine.forget_counts()  # today's daily-limit counts are read from the log
            await broadcast({"type": "cleared", "since": since if since is not None else 0})
        return {"deleted": result["deleted"]}

    @app.delete("/api/queries/{query_id}")
    async def query_delete(query_id: int):
        gone = await asyncio.to_thread(store.delete_query, query_id)
        if gone is None:
            raise HTTPException(404, "No such question.")
        engine.memory.forget(gone["sender_id"])
        if gone["ts"] >= engine.midnight():
            engine.forget_counts()
        await broadcast({"type": "cleared", "ids": [query_id]})
        return {"deleted": 1}

    # ---- knowledge base -----------------------------------------------------------------

    # ---- moving a library between computers (see bundle.py) -----------------------------

    transfer: dict = {"exporting": False, "job": None}

    def transfer_running() -> bool:
        job = transfer["job"]
        return transfer["exporting"] or (job is not None and job.running)

    def transfer_guard() -> None:
        if transfer_running():
            raise HTTPException(409, "A library export or import is already running.")
        if indexer.progress.state in ("running", "paused"):
            raise HTTPException(409, "Indexing is in progress. Let it finish (or stop it) first: the index is being written.")

    @app.get("/api/kb/export/plan")
    async def kb_export_plan():
        return await asyncio.to_thread(library_bundle.export_plan, index, data)

    @app.get("/api/kb/export")
    async def kb_export(names: list[str] = Query(default=[]), with_index: bool = True):
        transfer_guard()
        transfer["exporting"] = True
        try:
            export = await asyncio.to_thread(library_bundle.make_export, index, data, names, with_index)
        except library_bundle.BundleError as exc:
            transfer["exporting"] = False
            raise HTTPException(exc.status, str(exc)) from exc
        except BaseException:
            transfer["exporting"] = False
            raise

        def stream():
            try:
                yield from export.stream()
            finally:
                transfer["exporting"] = False

        return StreamingResponse(stream(), media_type="application/x-tar", background=BackgroundTask(export.cleanup),
                                 headers={"Content-Length": str(export.size), "Content-Disposition": f'attachment; filename="{export.filename}"'})

    @app.post("/api/kb/import")
    async def kb_import(request: Request, replace: bool = False):
        """The body is the bundle itself, streamed (not a form): it can be many gigabytes. Progress: GET /api/kb/import/status."""
        transfer_guard()
        chunks = {r[0]: r[1] for r in index.db.execute("SELECT zim, COUNT(*) FROM chunks GROUP BY zim")}
        target = {"zims": {z["name"] for z in index.list_zims()}, "chunks": chunks, "embedder": index.embedder_name(), "index_path": index.path}
        total = request.headers.get("content-length")
        job = library_bundle.ImportJob(data, target, replace=replace, node_embedder=current_embedder().name, total=int(total) if total and total.isdigit() else None)
        transfer["job"] = job
        job.start()
        try:
            async for chunk in request.stream():
                await asyncio.to_thread(job.feed, chunk)
            await asyncio.to_thread(job.end_feed)
            await asyncio.to_thread(job.read_done.wait, 3600)   # the bundle is read and checked (its checksums included) before we answer
            if job.read_failure:
                raise library_bundle.BundleError(*job.read_failure)
        except library_bundle.BundleError as exc:   # the worker already refused it: say why, now, instead of reading the rest
            await asyncio.to_thread(job.wait)
            raise HTTPException(exc.status, str(exc)) from exc
        except ClientDisconnect:
            job.abort("The upload was interrupted.")
            await asyncio.to_thread(job.wait)
            raise HTTPException(400, "The upload was interrupted.") from None
        return job.as_dict()

    @app.get("/api/kb/import/status")
    async def kb_import_status():
        job = transfer["job"]
        return job.as_dict() if job else {"phase": "idle"}

    @app.get("/api/kb/library")
    async def library():
        return index.list_zims()

    @app.post("/api/kb/library/import")
    async def import_zim(body: ImportZim):
        path = Path(body.path).expanduser()
        if not path.is_file():
            raise HTTPException(404, f"No file at {path}. Check the path and try again.")
        return register_zim(path)

    @app.delete("/api/kb/library/{name}")
    async def remove_zim(name: str):
        if not index.get_zim(name):
            raise HTTPException(404, "Not in the library.")
        if indexer.progress.state in ("running", "paused") and indexer.progress.zim == name:
            raise HTTPException(409, "Stop indexing this file before removing it.")
        index.remove_zim(name)
        return {"removed": name}

    @app.post("/api/kb/sample")
    async def kb_sample():
        """One-click tiny ZIM (12 articles) so a new user can try the whole flow before downloading anything."""
        return register_zim(make_sample_zim(data / "zim" / "sample.zim"))

    @app.post("/api/demo/seed")
    async def demo_seed():
        return {"added": await asyncio.to_thread(demo.seed, store)}

    @app.post("/api/kb/index/start")
    async def index_start(body: IndexStart):
        if not index.get_zim(body.zim):
            raise HTTPException(404, "Not in the library.")
        if transfer_running():
            raise HTTPException(409, "A library export or import is running. Start indexing when it has finished.")
        indexer.embedder = current_embedder()
        try:
            indexer.start(body.zim, max_articles=body.max_articles, lead_only=body.lead_only, mode=body.mode)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        return indexer.progress.as_dict()

    @app.post("/api/kb/index/pause")
    async def index_pause():
        indexer.pause()
        return indexer.progress.as_dict()

    @app.post("/api/kb/index/resume")
    async def index_resume():
        indexer.resume()
        return indexer.progress.as_dict()

    @app.post("/api/kb/index/stop")
    async def index_stop():
        indexer.stop()
        return indexer.progress.as_dict()

    @app.get("/api/kb/index/status")
    async def index_status():
        return indexer.progress.as_dict()

    @app.get("/api/kb/stats")
    async def kb_stats():
        return index.stats()

    @app.get("/api/kb/search")
    async def kb_search(q: str, k: int = 8):
        """Search playground: ranked chunks with per-signal scores."""
        chunks = await retriever.search(q, max(1, min(k, 20)))
        return {"mode": retriever.mode,
                "results": [{"title": c.title, "section": c.section, "text": c.text, "score": c.score,
                             "detail": c.detail} for c in chunks]}

    # ---- system / models ----------------------------------------------------------------

    @app.get("/api/system/hardware")
    async def hardware():
        hw = await asyncio.to_thread(system.detect_hardware, data)
        return {"hardware": hw, "suggestions": system.suggest_models(hw)}

    @app.get("/api/system/info")
    async def system_info():
        return {"version": __version__, "data_dir": str(data.resolve()), "static": ui_dir is not None,
                "disk_free_gb": round(shutil.disk_usage(data).free / 1e9, 1)}

    @app.get("/api/models")
    async def models():
        try:
            return {"installed": await list_models(native_base(settings()), (radio_options or {}).get("http_transport")),
                    "error": None}
        except Exception as exc:
            return {"installed": [], "error": f"Cannot reach Ollama at {native_base(settings())}. Is it running? "
                                              f"({exc.__class__.__name__})"}

    @app.get("/api/settings/defaults")
    async def settings_defaults() -> Settings:
        """For the UI's "reset to default" buttons."""
        return Settings()

    @app.post("/api/models/pull")
    async def models_pull(body: PullRequest):
        return pulls.start(native_base(settings()), body.tag.strip())

    @app.get("/api/models/pulls")
    async def models_pulls():
        return list(pulls.jobs.values())

    @app.post("/api/model/modelfile")
    async def modelfile_build(body: ModelfileBody) -> Settings:
        """Build an Ollama model from `FROM <the chosen model>` and this prompt, and use it. The security rules are added to the prompt here."""
        s, prompt = settings(), body.prompt.strip()
        if not prompt or len(prompt) > 4000:
            raise HTTPException(400, "Write a prompt of up to 4000 characters.")
        if s.llm_backend != "openai":
            raise HTTPException(400, "A built model needs a real model, not the demo one.")
        name = modelfile_name(s.llm_model)
        try:
            await create_model(native_base(s), name, s.llm_model, safety.hardened(prompt), (radio_options or {}).get("http_transport"))
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        new = s.model_copy(update={"modelfile_prompt": prompt, "modelfile_model": name, "modelfile_base": s.llm_model})
        state["settings"] = new
        store.save_settings(new)
        return new

    @app.delete("/api/model/modelfile")
    async def modelfile_remove() -> Settings:
        """Go back to the plain model and the prompt in the Tuning box; the built model is removed from Ollama (best effort)."""
        s = settings()
        if s.modelfile_model:
            await delete_model(native_base(s), s.modelfile_model, (radio_options or {}).get("http_transport"))
        new = s.model_copy(update={"modelfile_prompt": "", "modelfile_model": "", "modelfile_base": ""})
        state["settings"] = new
        store.save_settings(new)
        return new

    @app.post("/api/model/try")
    async def model_try(body: TryRequest):
        """The Model page's "try it" box: full pipeline with unsaved overrides, nothing sent or logged."""
        overrides = {k: v for k, v in (("system_prompt", body.system_prompt), ("temperature", body.temperature),
                                       ("max_tokens", body.max_tokens)) if v is not None}
        s = settings().model_copy(update=overrides)
        started = asyncio.get_running_loop().time()
        try:
            gen = await engine.generate(body.question, s)
        except Exception as exc:  # LLMError and anything else: report it, don't crash the page
            raise HTTPException(502, str(exc) or exc.__class__.__name__) from exc
        return {"parts": gen.parts, "bytes": [fitter.byte_len(p) for p in gen.parts], "byte_limit": s.byte_limit,
                "raw": gen.raw, "compressed": gen.compressed, "fallback": gen.fallback, "mesh": gen.mesh, "latency_s": round(asyncio.get_running_loop().time() - started, 2),
                "sources": gen.sources, "searched_as": gen.searched, "chunks": [{"title": c.title, "section": c.section, "score": c.score, "text": c.text} for c in gen.chunks]}

    @app.get("/api/memory")
    async def memory_status():
        """How many people the node is remembering a conversation with (never what was said)."""
        return {"people": len(engine.memory), "hours": settings().memory_hours}

    @app.post("/api/memory/clear")
    async def memory_clear():
        return {"cleared": engine.memory.clear()}

    @app.get("/api/wizard")
    async def wizard_get():
        return store.get_json("wizard", {"done": [], "skipped": [], "finished": False, "step": 0})

    @app.put("/api/wizard")
    async def wizard_put(body: dict):
        keep = {k: body[k] for k in ("done", "skipped", "finished", "step") if k in body}
        store.set_json("wizard", {**store.get_json("wizard", {"done": [], "skipped": [], "finished": False, "step": 0}), **keep})
        return store.get_json("wizard")

    # ---- stats / exports ----------------------------------------------------------------

    @app.get("/api/stats/activity")
    async def activity():
        return {"hours": store.activity_24h(), **store.today_stats()}

    @app.get("/api/queries/export.csv")
    async def export_csv():
        import csv
        import io
        import time as _time

        def rows():
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["time", "sender_id", "sender_name", "question", "answer", "bytes", "byte_limit", "parts",
                        "latency_s", "sources"])
            yield buf.getvalue()
            for r in store.export_rows():
                buf.seek(0), buf.truncate()
                # Questions and names come from strangers: text that starts with = + - @ would run as a formula in a spreadsheet.
                w.writerow([csv_cell(c) for c in [_time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(r["ts"])), r["sender_id"],
                            r["sender_name"], r["question"], r["answer"].replace("\n", " | "), r["bytes"],
                            r["byte_limit"], r["parts"], r["latency_s"], r["sources"]]])
                yield buf.getvalue()
        return StreamingResponse(rows(), media_type="text/csv",
                                 headers={"Content-Disposition": 'attachment; filename="lorapedia-log.csv"'})

    @app.get("/api/settings/backup")
    async def settings_backup():
        return Response(settings().model_dump_json(indent=2), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="lorapedia-settings.json"'})

    # ---- the mesh: nodes the radio has heard (kept in mesh.db) --------------------------------------

    class NoteBody(BaseModel):
        label: str | None = None
        note: str | None = None

    def mesh_node_id(node_id: str) -> str:
        if not NODE_ID_RE.match(node_id):
            raise HTTPException(404, "That is not a node id.")
        return node_id

    @app.get("/api/mesh/nodes")
    async def mesh_nodes():
        rows = await asyncio.to_thread(mesh.rows)
        return {"nodes": rows, "summary": mesh.summary(rows), "recording": mesh.recording,
                "retention_days": settings().mesh_retention_days, "radio": radio.active}

    @app.get("/api/mesh/nodes/{node_id}")
    async def mesh_node(node_id: str, days: int = 7):
        node_id = mesh_node_id(node_id)
        row = next((r for r in await asyncio.to_thread(mesh.rows) if r["id"] == node_id), None)
        if row is None:
            raise HTTPException(404, "No node with that id has been heard.")
        since = mesh._clock() - max(1, min(days, 90)) * 86400
        return {"node": row, "telemetry": await asyncio.to_thread(mesh_store.telemetry, node_id, since),
                "positions": await asyncio.to_thread(mesh_store.positions, node_id)}

    @app.put("/api/mesh/nodes/{node_id}/note")
    async def mesh_node_note(node_id: str, body: NoteBody):
        try:
            return await asyncio.to_thread(mesh_store.set_note, mesh_node_id(node_id), body.label, body.note)
        except NoteError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ---- the Radio settings page: the radio's own configuration -----------------------------------------------------------------

    async def run_config(fn, *args):
        """Run a blocking radio call in a worker thread and turn a refusal into the matching HTTP error."""
        try:
            return await asyncio.to_thread(fn, *args)
        except ConfigError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @app.get("/api/radio/config")
    async def radio_config_view():
        return await run_config(radio_config.view)

    @app.get("/api/radio/close-range")
    async def radio_close_range():
        """Everything the "replies to nearby devices are being lost" banner needs: how many deliveries failed for that reason in the last day, and what
        this radio's transmit power is. The fix itself is an ordinary change through PUT /api/radio/config, so it is confirmed, copied and reversible."""
        view = await asyncio.to_thread(radio_config.view)
        lora = next((s for s in view["sections"] if s["name"] == "lora"), {"fields": []})
        field = lambda name: next((f["value"] for f in lora["fields"] if f["name"] == name), None)
        return {"failures": store.close_range_failures(time.time() - 86400), "tx_power": field("tx_power"), "rx_boosted_gain": field("sx126x_rx_boosted_gain"),
                "suggested_tx_power": CLOSE_RANGE_DBM, "connected": view["connected"], "writable": view["writable"]}

    @app.post("/api/radio/config/pull")
    async def radio_config_pull():
        return await run_config(radio_config.pull)

    @app.put("/api/radio/config")
    async def radio_config_save(body: ConfigChanges):
        return await run_config(radio_config.save, body.changes)

    @app.get("/api/radio/config/backups/{backup_id}")
    async def radio_config_backup(backup_id: int):
        row = store.radio_backup(backup_id)
        if row is None:
            raise HTTPException(404, "That copy doesn't exist.")
        return row

    @app.post("/api/radio/config/backups/{backup_id}/restore")
    async def radio_config_restore(backup_id: int, body: RestoreRequest):
        return await run_config(radio_config.restore, backup_id, body.force)

    @app.put("/api/radio/config/names")
    async def radio_config_names(body: OwnerNames):
        return await run_config(radio_config.set_names, body.long_name, body.short_name)

    @app.put("/api/radio/config/position")
    async def radio_config_position(body: FixedPosition):
        return await run_config(radio_config.set_position, body.lat, body.lon, body.alt)

    @app.delete("/api/radio/config/position")
    async def radio_config_position_clear():
        return await run_config(radio_config.clear_position)

    # ---- the Messages page: what you type yourself ----------------------------------------------------------------

    def message_error(exc: MessageError) -> HTTPException:
        return HTTPException(exc.status, str(exc))

    def display_names() -> dict[str, str]:
        """Your own view: a node's label if you gave it one, else its name (the replies the AI sends never use the label)."""
        return {r["id"]: r["display"] for r in mesh.rows()}

    @app.get("/api/messages/threads")
    async def message_threads():
        names, now = display_names(), time.time()
        return [{**t, "name": names.get(t["node_id"]) or t["node_id"], "chatting": bool(t["until"] and t["until"] > now)}
                for t in store.threads()]

    @app.get("/api/messages/thread/{node_id}")
    async def message_thread(node_id: str):
        node_id = mesh_node_id(node_id)
        until = store.chat_until(node_id)
        return {"node_id": node_id, "name": display_names().get(node_id) or node_id, "messages": store.thread(node_id),
                "chatting": bool(until and until > time.time()), "chat_until": until, "radio": radio.active}

    @app.post("/api/messages/dm")
    async def message_dm(body: DirectMessage):
        try:
            return await messenger.send_dm(body.node_id, body.text)
        except MessageError as exc:
            raise message_error(exc) from exc

    @app.post("/api/messages/chat/{node_id}/end")
    async def message_chat_end(node_id: str):
        return {"ended": messenger.end_chat(mesh_node_id(node_id))}

    @app.get("/api/messages/public")
    async def message_public():
        return {"enabled": settings().operator_public_post, "connected": radio.active == "meshtastic", "channels": radio.channels(),
                "posts": store.public_posts(), "gap_s": PUBLIC_GAP_S}

    @app.post("/api/messages/public")
    async def message_public_post(body: PublicPost):
        try:
            return await messenger.post_public(body.text, body.channel, body.confirm)
        except MessageError as exc:
            raise message_error(exc) from exc

    @app.get("/api/mesh/data")
    async def mesh_data():
        path = data / "mesh.db"
        return {"recording": mesh.recording, "retention_days": settings().mesh_retention_days, "datasets": await asyncio.to_thread(mesh_store.counts),
                "size": path.stat().st_size if path.exists() else 0}

    # ---- street-map tiles (off until Settings -> Map background is on; see maptiles.py) --------------

    @app.get("/api/map/tiles")
    async def map_tiles_info():
        info = await asyncio.to_thread(app.state.tiles.stats)
        return {"enabled": settings().map_tiles, "attribution": ATTRIBUTION, **info}

    @app.delete("/api/map/tiles")
    async def map_tiles_clear():
        return {"removed": await asyncio.to_thread(app.state.tiles.clear)}

    @app.get("/api/map/tiles/{z}/{x}/{y}.png")
    async def map_tile(z: int, x: int, y: int):
        if not settings().map_tiles:
            raise HTTPException(404, "The street map is off. Turn it on in Settings.")
        try:
            png = await app.state.tiles.get(z, x, y)
        except TileError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    # ---- the pages built on the history: map trails, telemetry, trends -------------------------------

    def clamp(value, low, high):
        return max(low, min(value, high))

    @app.get("/api/mesh/trails")
    async def mesh_trails(days: int = 7, max_points: int = 150):
        """Where nodes have been: {node: [[lat, lon, ts], ...]}, at most max_points each, nodes that have not moved left out."""
        since = mesh._clock() - clamp(days, 1, 90) * 86400
        return {"days": clamp(days, 1, 90), "trails": await asyncio.to_thread(mesh_store.trails, since, clamp(max_points, 10, 500))}

    @app.get("/api/mesh/telemetry/series")
    async def mesh_series(metric: str = "battery", nodes: str = "", hours: int = 72, max_points: int = 300):
        """One metric over time for the given nodes (comma separated ids), or for the eight that reported it most recently."""
        if metric not in MESH_METRICS:
            raise HTTPException(400, f"Unknown metric. Choose one of: {', '.join(MESH_METRICS)}.")
        ids = [n for n in nodes.split(",") if n]
        if len(ids) > 12 or not all(NODE_ID_RE.match(n) for n in ids):
            raise HTTPException(400, "Give up to 12 node ids like !a1b2c3d4, separated by commas.")
        since = mesh._clock() - clamp(hours, 1, 24 * 90) * 3600
        series = await asyncio.to_thread(mesh_store.series, metric, since, ids or None, clamp(max_points, 10, 1000))
        if not ids and len(series) > 8:  # no nodes asked for: the eight that spoke most recently
            keep = sorted(series, key=lambda n: series[n][-1][0], reverse=True)[:8]
            series = {n: series[n] for n in keep}
        return {"metric": metric, "hours": clamp(hours, 1, 24 * 90), "series": series}

    @app.get("/api/mesh/telemetry/readings")
    async def mesh_readings(hours: int = 24, limit: int = 200, node: str = ""):
        if node and not NODE_ID_RE.match(node):
            raise HTTPException(404, "That is not a node id.")
        since = mesh._clock() - clamp(hours, 1, 24 * 90) * 3600
        return {"readings": await asyncio.to_thread(mesh_store.readings, since, clamp(limit, 1, 1000), node or None)}

    @app.get("/api/mesh/telemetry/export.csv")
    async def mesh_telemetry_csv(days: int = 30):
        import csv
        import io
        import time as _time
        since = mesh._clock() - clamp(days, 1, 365) * 86400
        data = await asyncio.to_thread(mesh_store.readings, since, 200000)

        def rows():
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["time", "node_id", "node_name", "kind", *MESH_METRICS, "snr_db", "rssi_dbm", "relays"])
            yield buf.getvalue()
            for r in reversed(data):  # oldest first
                buf.seek(0), buf.truncate()
                w.writerow([csv_cell(c) for c in [_time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(r["ts"])), r["node_id"],
                                                  r["node_label"] or r["node_name"] or r["node_short"] or "", r["kind"],
                                                  *[r[m] for m in MESH_METRICS], r["snr"], r["rssi"], r["hops"]]])
                yield buf.getvalue()
        return StreamingResponse(rows(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="lorapedia-telemetry.csv"'})

    @app.get("/api/mesh/sensors")
    async def mesh_sensors(hours: float = 1):
        """What the sensor nodes around you report: the average of each node's own average (a chatty node does not outweigh a quiet one)."""
        window = clamp(hours, 0.25, 24 * 7)
        per_node = await asyncio.to_thread(mesh_store.sensor_averages, mesh._clock() - window * 3600)
        avg = {}
        for key in ("temperature", "humidity", "pressure"):
            vals = [n[key] for n in per_node if n[key] is not None]
            avg[key] = round(sum(vals) / len(vals), 1) if vals else None
        return {"hours": window, "average": avg,
                "nodes": [{"id": n["node_id"], "name": n["label"] or n["name"] or n["short"] or n["node_id"], "readings": n["n"], "last": n["last"],
                           "temperature": n["temperature"], "humidity": n["humidity"], "pressure": n["pressure"]} for n in per_node]}

    @app.get("/api/mesh/trends/packets")
    async def mesh_trend_packets(days: int = 14, kind: str = ""):
        """Packets heard per hour (counts only), for the busiest-hours chart and the heat map. Hours are UTC hours since 1970."""
        since = int((mesh._clock() - clamp(days, 1, 30) * 86400) // 3600)
        return {"days": clamp(days, 1, 30), "hours": await asyncio.to_thread(mesh_store.packet_hours, since, kind[:40] or None),
                "kinds": await asyncio.to_thread(mesh_store.packet_kinds, since)}

    @app.get("/api/mesh/trends/hops")
    async def mesh_trend_hops(days: int = 7):
        """How many relays the packets we heard had passed through, per hour, with the headline numbers."""
        since = int((mesh._clock() - clamp(days, 1, 30) * 86400) // 3600)
        hours = await asyncio.to_thread(mesh_store.hop_hours, since)
        total = sum(n for _, _, n in hours)
        return {"days": clamp(days, 1, 30), "hours": hours,
                "summary": {"packets": total, "average_relays": round(sum(h * n for _, h, n in hours) / total, 2) if total else None,
                            "share_direct": round(sum(n for _, h, n in hours if h == 0) / total, 3) if total else None,
                            "furthest": max((h for _, h, n in hours), default=None)}}

    # ---- traceroute and link quality -------------------------------------------------------------------

    def _by_num() -> dict:
        return {r["num"]: {"id": r["id"], "name": r["display"], "lat": r["lat"], "lon": r["lon"]} for r in mesh.rows() if r.get("num")}

    def _my_num() -> int | None:
        try:
            return int(radio.node_id[1:], 16)
        except ValueError:
            return None

    async def _trace_send(node_id: str, hop_limit: int, timeout: float) -> dict:
        if radio.active == "meshtastic":
            return await radio.traceroute(node_id, hop_limit, timeout)
        rows = await asyncio.to_thread(mesh.rows)
        return mesh_sim.simulated_reply(node_id, hop_limit, rows, _my_num() or 0)  # no radio: a made-up route, marked as such

    tracer = TracerouteService(mesh_store, _trace_send, _by_num, lambda: radio.node_id, _my_num)
    app.state.tracer = tracer

    class TraceBody(BaseModel):
        node_id: str
        hop_limit: int = 3

    @app.post("/api/mesh/traceroute", status_code=202)
    async def mesh_traceroute(body: TraceBody):
        """Start a traceroute to one node we have heard of. It transmits over the radio (nothing, with the simulator)."""
        known = {r["id"] for r in await asyncio.to_thread(mesh.rows)}
        if body.node_id.strip().lower() not in known:
            raise HTTPException(400, "That node has not been heard yet, so there is nothing to trace to.")
        try:
            return {"id": tracer.start(body.node_id, body.hop_limit), "simulated": radio.active != "meshtastic"}
        except Busy as exc:
            raise HTTPException(409, str(exc)) from exc
        except TracerouteError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/mesh/traceroute/{rid}")
    async def mesh_traceroute_state(rid: int):
        st = tracer.state(rid)
        if st is None:
            raise HTTPException(404, "That traceroute is no longer known. See the history.")
        return st

    @app.get("/api/mesh/traceroutes")
    async def mesh_traceroutes(limit: int = 30, before: int = 0):
        rows = await asyncio.to_thread(mesh_store.traceroutes, clamp(limit, 1, 200), before or None)
        names = {r["id"]: r["display"] for r in await asyncio.to_thread(mesh.rows)}
        return {"traceroutes": [{**r, "node_name": names.get(r["node_id"])} for r in rows]}

    @app.get("/api/mesh/links")
    async def mesh_links(days: int = 7):
        """How well each node heard DIRECTLY (no relay) is received: the signal that describes the node itself, with its distance."""
        days = clamp(days, 1, 30)
        summary = await asyncio.to_thread(mesh_store.links_summary, int((mesh._clock() - days * 86400) // 3600))
        rows = {r["id"]: r for r in await asyncio.to_thread(mesh.rows)}
        us = next((r for r in rows.values() if r["us"] and r["lat"] is not None), None)
        out = []
        for s in summary:
            r = rows.get(s["node_id"])
            if r is None:
                continue
            d = distance_km(us["lat"], us["lon"], r["lat"], r["lon"]) if us and r["lat"] is not None else None
            out.append({"id": s["node_id"], "name": r["display"], "lat": r["lat"], "lon": r["lon"], "distance_km": round(d, 3) if d is not None else None,
                        "packets": s["n"], "snr_avg": round(s["snr_avg"], 1), "snr_min": s["snr_min"], "snr_max": s["snr_max"],
                        "rssi_avg": round(s["rssi_avg"]), "rssi_min": s["rssi_min"], "rssi_max": s["rssi_max"], "last": s["last_hour"] * 3600})
        far = max((x for x in out if x["distance_km"] is not None), key=lambda x: x["distance_km"], default=None)
        return {"days": days, "us": {"lat": us["lat"], "lon": us["lon"]} if us else None, "links": out,
                "farthest": {"id": far["id"], "name": far["name"], "distance_km": far["distance_km"]} if far else None}

    @app.post("/api/mesh/demo")
    async def mesh_demo():
        """Fill the node list with a made-up mesh (like the demo conversations), so the pages can be seen without a radio."""
        n = mesh_sim.seed(mesh, mesh._clock())
        await mesh.flush()
        return {"observations": n}

    # ---- backups of the settings and question log ----------------------------------------------

    @app.get("/api/backups")
    async def backups_list():
        return backups.status()

    @app.post("/api/backups")
    async def backups_create():
        try:
            return await asyncio.to_thread(backups.create, "manual")
        except BackupError as exc:
            raise HTTPException(500, exc.message) from exc

    @app.post("/api/backups/upload")
    async def backups_upload(request: Request):
        """The raw bytes of a backup file (made elsewhere): checked, then kept like any other."""
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "That file is too large to be a LoRaPedia backup.")
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "That file is too large to be a LoRaPedia backup.")
        try:
            return await asyncio.to_thread(backups.add_upload, bytes(data))
        except BackupError as exc:
            raise HTTPException(400, exc.message) from exc

    @app.get("/api/backups/{name}/download")
    async def backups_download(name: str):
        try:
            path = backups.file(name)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(path, media_type="application/vnd.sqlite3", filename=name)

    @app.delete("/api/backups/{name}")
    async def backups_delete(name: str):
        try:
            backups.delete(name)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"deleted": name}

    @app.post("/api/backups/{name}/restore")
    async def backups_restore(name: str):
        try:
            result = await asyncio.to_thread(backups.restore, name)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except BackupError as exc:
            raise HTTPException(400, exc.message) from exc
        state["settings"] = store.load_settings()  # the restored settings take effect now
        radio.wake()  # connection settings may have changed
        return result

    # ---- ZIM catalog + downloads (the only online step, always user-initiated) -----------

    @app.get("/api/kb/catalog")
    async def kb_catalog():
        try:
            return await fetch_catalog((radio_options or {}).get("http_transport"))
        except DownloadError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/kb/downloads")
    async def dl_start(body: DownloadRequest):
        try:
            return downloader.start(body.url.strip()).as_dict()
        except DownloadError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/kb/downloads")
    async def dl_list():
        return [j.as_dict() for j in downloader.jobs.values()]

    @app.post("/api/kb/downloads/{job_id}/{action}")
    async def dl_action(job_id: str, action: str):
        if job_id not in downloader.jobs or action not in ("pause", "resume", "cancel"):
            raise HTTPException(404, "No such download.")
        getattr(downloader, action)(job_id)
        return downloader.jobs[job_id].as_dict()

    # ---- one-click Wikipedia packages (modelled on Project NOMAD's curated list) ---------

    def package_state(pkg: dict) -> dict:
        prefix = f"wikipedia_en_{pkg['variant']}_"
        zim = next((z for z in index.list_zims() if z["name"].startswith(prefix)), None)
        job = next((j for j in downloader.jobs.values() if j.filename.startswith(prefix) and j.state != "done"), None)
        out = {**pkg, "needs_mb": round(pkg["approx_mb"] * packages.DISK_MARGIN), "state": "available", "progress": 0.0,
               "filename": None, "articles": 0, "detail": None, "installed_edition": None,
               "update": next((u for u in wiki_updates.status()["available"] if u["package"] == pkg["id"]), None)}
        if job:
            pct = job.bytes / job.total if job.total else 0.0
            out.update(filename=job.filename, progress=pct, detail=job.error)
            out["state"] = {"running": "downloading", "paused": "paused", "error": "error"}.get(job.state, "available")
            return out
        if zim:
            ip = indexer.progress
            out.update(filename=zim["name"], articles=zim["indexed_articles"], installed_edition=edition(zim["name"]))
            if ip.zim == zim["name"] and ip.state in ("running", "paused"):
                out.update(state="indexing", progress=ip.entries_done / ip.entries_total if ip.entries_total else 0.0)
            elif ip.zim == zim["name"] and ip.state == "error":
                out.update(state="error", detail=ip.error)
            elif zim["name"] in installs and zim["status"] != "done":
                out.update(state="indexing", progress=0.0)  # downloaded, waiting its turn
            elif zim["status"] == "done":
                out["state"] = "ready"
            else:
                out["state"] = "downloaded"  # in the library but not indexed (e.g. imported by hand)
        return out

    @app.get("/api/kb/packages")
    async def kb_packages():
        return [package_state(p) for p in packages.PACKAGES]

    class InstallError(Exception):
        def __init__(self, status: int, message: str) -> None:
            super().__init__(message)
            self.status, self.message = status, message

    async def install_package(package_id: str, *, replace: bool = False, replace_names: list[str] | None = None,
                              allow_rebuild: bool = True) -> dict:
        """Download, add to the library and index, in one step. Checks the cheap failure causes first.

        replace_names: retire exactly these library files once the new one is ready (used by updates, so only the
        older edition of the SAME package goes). allow_rebuild=False refuses instead of rebuilding the whole index."""
        pkg = packages.BY_ID.get(package_id)
        if not pkg:
            raise InstallError(404, "Unknown package.")
        # An embedding model that is missing would fail only after a long download; find out now.
        try:
            await current_embedder().embed(["probe"])
        except EmbedError as exc:
            raise InstallError(400, f"{exc} (Or turn on keyword-only search on the Model page.)") from exc
        try:
            info = await packages.resolve(pkg, (radio_options or {}).get("http_transport"))
        except Exception as exc:
            raise InstallError(502, str(exc)) from exc
        if index.get_zim(info["filename"]):
            raise InstallError(409, f"{pkg['name']} ({info['version']}) is already installed.")
        free_mb = shutil.disk_usage(data).free / 1e6
        need_mb = info["size_mb"] * packages.DISK_MARGIN
        part = data / "zim" / f"{info['filename']}.part"
        need_mb -= (part.stat().st_size / 1e6) if part.exists() else 0  # a resumed download needs less
        if free_mb < need_mb:
            raise InstallError(400, f"Not enough disk space: {pkg['name']} needs about {need_mb / 1000:.1f} GB "
                                    f"(including its search index) and {free_mb / 1000:.1f} GB is free.")
        built_with = index.embedder_name()
        rebuild = built_with is not None and built_with != current_embedder().name
        if rebuild and not allow_rebuild:
            raise InstallError(409, f"Your search index was built with '{built_with}' but you now use '{current_embedder().name}', "
                                    "so this needs the whole index rebuilt. Do that by hand from the Knowledge page.")
        if rebuild and not replace:
            raise InstallError(409, f"Your search index was built with '{built_with}' but you now use "
                                    f"'{current_embedder().name}'. Installing means rebuilding the index from "
                                    "scratch (your files are not deleted). Confirm to rebuild and install.")
        retire = []
        if rebuild:
            retire = [z["name"] for z in index.list_zims()]  # everything must be re-indexed with the new embedder
        elif replace_names is not None:
            retire = [n for n in replace_names if index.get_zim(n)]
        elif replace:
            retire = [z["name"] for z in index.list_zims() if packages.package_for_filename(z["name"])]
        installs[info["filename"]] = {"package": pkg["id"], "replace": retire}
        try:
            downloader.start(info["url"])
        except DownloadError as exc:
            raise InstallError(400, str(exc)) from exc
        return {**package_state(pkg), "version": info["version"], "size_mb": info["size_mb"], "source": info["source"]}

    @app.post("/api/kb/packages/{package_id}/install")
    async def kb_package_install(package_id: str, body: InstallRequest):
        try:
            return await install_package(package_id, replace=body.replace)
        except InstallError as exc:
            raise HTTPException(exc.status, exc.message) from exc

    @app.get("/api/kb/updates")
    async def kb_updates():
        return wiki_updates.status()

    @app.post("/api/kb/updates/check")
    async def kb_updates_check():
        """"Check now" for Wikipedia editions: always allowed, even with the periodic check off."""
        result = await wiki_updates.check()
        return {**wiki_updates.status(), "result": result}

    @app.post("/api/kb/packages/{package_id}/update")
    async def kb_package_update(package_id: str):
        """Install the newer edition of an installed package; its older edition is retired once the new one is ready."""
        try:
            return await wiki_updates.apply(package_id, who="user")
        except InstallError as exc:
            raise HTTPException(exc.status, exc.message) from exc
        except LookupError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ---- app updates (GitHub releases; applied by the separate updater container) -----------------

    @app.get("/api/updates/status")
    async def updates_status():
        return await updates.status()

    @app.post("/api/updates/check")
    async def updates_check():
        """The "Check now" button: always allowed, even with the periodic check off."""
        result = await updates.check(manual=True)
        return {**await updates.status(), "result": result}

    @app.post("/api/updates/leave-beta")
    async def updates_leave_beta():
        """"Return to stable": stop offering betas, back up, and move a node running a beta to the newest stable release."""
        put = settings().model_copy(update={"update_channel": "stable"})  # first, so no beta is offered again whatever happens next
        state["settings"] = put
        store.save_settings(put)
        try:
            return await updates.leave_beta(who="user")
        except UpdateError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/updates/apply")
    async def updates_apply():
        """Takes no parameters: the updater decides what to install from GitHub itself and verifies its signature."""
        try:
            return await updates.apply(who="user")
        except UpdateError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ---- live feed ----------------------------------------------------------------------

    @app.websocket("/ws")
    async def ws_feed(ws: WebSocket):
        await ws.accept()
        sockets.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            sockets.discard(ws)

    if ui_dir:  # serve the built UI; hash routing means no SPA fallback is needed
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")
    return app


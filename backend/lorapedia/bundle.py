"""Moving a library (Wikipedia files and their search index) from one LoRaPedia to another, as one plain `.tar` file.

Why: indexing a big Wikipedia file takes hours (it embeds every passage), and the download is gigabytes. A bundle lets a node that has
already done that work hand it to another one, or keep a copy.

What is in a bundle, in this order (so the small, checkable parts come first and a wrong bundle is refused before the big files are read):

    manifest.json    what is inside: the library entries, their sizes, and which search model built the index
    index.db         (optional) a standalone index database holding ONLY the chosen entries: passages, full-text index and vectors
    zim/<name>.zim   each Wikipedia (ZIM) file, byte for byte
    checksums.json   sha256 of index.db and every ZIM, written last because it is computed while the bundle is streamed

Export streams the tar straight from disk (nothing is held in memory and no copy of the ZIMs is made); only `index.db` needs temporary space.
Import reads the upload as a stream too, writes each file to a temporary place inside the data folder, checks everything (names, sizes, checksums,
that each ZIM opens, that the index database has the expected shape and no views or triggers), and only then moves the files in and merges the
index rows in one transaction. Nothing in a bundle is ever used as a path: names are matched against a strict pattern and written to fixed places.
"""
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import sqlite3
import tarfile
import threading
import time
import uuid
from pathlib import Path

import sqlite_vec

from . import __version__
from .index import Index, keeps_bits, remove_zim_rows
from .zim import ZimReader

log = logging.getLogger(__name__)

FORMAT = 1
MANIFEST, INDEX_DB, CHECKSUMS = "manifest.json", "index.db", "checksums.json"
ZIM_PREFIX = "zim/"
ZIM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,88}\.zim$")  # short enough that a tar header never needs a long-name extension
BLOCK, RECORD, CHUNK = 512, 10240, 1 << 20
MAX_SMALL = 1 << 20          # manifest.json and checksums.json are tiny; anything bigger is not one
TEMP = ".transfer"           # inside the data folder, so a move into data/zim is a rename, never a copy
HEX = "0" * 64


class BundleError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n} B"


# ---- the tar layout (written by hand, so a bundle can be streamed and its length known before the first byte) --------------------------------


def tar_header(name: str, size: int) -> bytes:
    ti = tarfile.TarInfo(name)
    ti.size, ti.mode, ti.mtime = size, 0o644, 0
    buf = ti.tobuf(tarfile.GNU_FORMAT, "utf-8", "surrogateescape")  # GNU format: sizes past 8 GiB are fine (a full Wikipedia is bigger than that)
    assert len(buf) == BLOCK
    return buf


def padding(n: int) -> int:
    return -n % BLOCK


def tar_length(sizes: list[int]) -> int:
    total = sum(BLOCK + n + padding(n) for n in sizes) + 2 * BLOCK   # headers, data, and the two empty blocks that end a tar
    return total + (-total % RECORD)


def dumps(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


# ---- export ----------------------------------------------------------------------------------------------------------------------------


def build_index_db(src_path: str | Path, dest_path: str | Path, names: list[str]) -> dict:
    """A standalone index database holding only `names`: their passages (same ids), full-text entries and vectors. Returns {chunks, embedder, dim}."""
    out = Index(dest_path)
    db = out.db
    db.isolation_level = None
    marks = ",".join("?" * len(names))
    db.execute("ATTACH DATABASE ? AS src", (str(src_path),))
    try:
        db.execute("BEGIN")
        emb = db.execute("SELECT v FROM src.meta WHERE k='embedder'").fetchone()
        dim = db.execute("SELECT v FROM src.meta WHERE k='dim'").fetchone()
        if emb and dim:
            db.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(embedding float[{int(dim[0])}])")
            db.execute("INSERT OR REPLACE INTO meta VALUES ('embedder', ?)", (emb[0],))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('dim', ?)", (dim[0],))
        db.execute(f"INSERT INTO zims(name, path, title, entries, articles, added) SELECT name, '', title, entries, articles, added FROM src.zims WHERE name IN ({marks})", names)
        db.execute("INSERT INTO index_state(zim, last_entry, articles, chunks, status, params, error, updated, phase, rest_from) "
                   f"SELECT zim, last_entry, articles, chunks, status, params, error, updated, phase, rest_from FROM src.index_state WHERE zim IN ({marks})", names)
        db.execute("INSERT INTO chunks(id, zim, entry_id, title, section, ord, text) "
                   f"SELECT id, zim, entry_id, title, section, ord, text FROM src.chunks WHERE zim IN ({marks})", names)
        db.execute("INSERT INTO chunks_fts(rowid, title, text) SELECT id, title, text FROM main.chunks")
        if emb and dim:
            db.execute("INSERT INTO vec_chunks(rowid, embedding) SELECT v.rowid, v.embedding FROM src.vec_chunks v JOIN main.chunks c ON c.id = v.rowid")
        chunks = db.execute("SELECT COUNT(*) FROM main.chunks").fetchone()[0]
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()
    return {"chunks": chunks, "embedder": emb[0] if emb else None, "dim": int(dim[0]) if dim else None}


def export_plan(index: Index, data_dir: Path) -> dict:
    """What can be exported, with sizes, for the page to show before anything is built."""
    items = []
    total_chunks = index.chunk_count()
    for z in index.list_zims():
        path = Path(z["path"])
        ok = path.is_file() and bool(ZIM_NAME.match(z["name"]))
        items.append({"name": z["name"], "title": z["title"] or z["name"], "available": ok,
                      "problem": None if ok else ("the file is missing" if not path.is_file() else "its name cannot be put in a bundle"),
                      "zim_bytes": path.stat().st_size if path.is_file() else 0, "articles": z["articles"],
                      "indexed_chunks": z["indexed_chunks"], "status": z["status"]})
    index_file = Path(index.path)
    return {"items": items, "total_chunks": total_chunks, "index_bytes": index_file.stat().st_size if index_file.exists() else 0,
            "embedder": index.embedder_name(), "free_bytes": free_bytes(data_dir)}


class Export:
    """A bundle ready to stream: `size` is exact, `stream()` yields the bytes, `cleanup()` removes the temporary index database."""

    def __init__(self, workdir: Path, members: list[tuple[str, int, Path | bytes]], filename: str, manifest: dict):
        self.workdir, self.members, self.filename, self.manifest = workdir, members, filename, manifest
        self.trailer = dumps({"sha256": {n: HEX for n, _, _ in members if n != MANIFEST}})   # same length as the real one: hex digests have a fixed size
        self.size = tar_length([s for _, s, _ in members] + [len(self.trailer)])

    def stream(self):
        sums: dict[str, str] = {}
        try:
            for name, size, source in self.members:
                yield tar_header(name, size)
                if isinstance(source, bytes):
                    yield source
                else:
                    h, sent = hashlib.sha256(), 0
                    with open(source, "rb") as f:
                        while chunk := f.read(CHUNK):
                            sent += len(chunk)
                            if sent > size:
                                raise BundleError(409, f"{name} grew while it was being exported.")
                            h.update(chunk)
                            yield chunk
                    if sent != size:
                        raise BundleError(409, f"{name} changed while it was being exported.")
                    sums[name] = h.hexdigest()
                yield b"\0" * padding(size)
            trailer = dumps({"sha256": sums})
            assert len(trailer) == len(self.trailer)
            yield tar_header(CHECKSUMS, len(trailer))
            yield trailer + b"\0" * padding(len(trailer))
            yield b"\0" * (self.size - self._written_before_end())   # the two empty blocks that end a tar, and the padding to a whole record
        finally:
            self.cleanup()

    def _written_before_end(self) -> int:
        sizes = [s for _, s, _ in self.members] + [len(self.trailer)]
        return sum(BLOCK + n + padding(n) for n in sizes)

    def cleanup(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


def make_export(index: Index, data_dir: Path, names: list[str], with_index: bool) -> Export:
    """Check the request, build the temporary index database if wanted, and return the bundle ready to stream. Raises BundleError."""
    if not names or len(set(names)) != len(names):
        raise BundleError(400, "Choose at least one library entry (each once).")
    items = []
    for name in names:
        z = index.get_zim(name)
        if not z:
            raise BundleError(404, f"'{name}' is not in the library.")
        path = Path(z["path"])
        if not ZIM_NAME.match(name):
            raise BundleError(400, f"'{name}' has a name a bundle cannot carry (letters, digits, dots, dashes and underscores only).")
        if not path.is_file():
            raise BundleError(409, f"The file for '{name}' is missing from this computer, so it cannot be exported.")
        items.append((z, path))

    counts = {n: index.db.execute("SELECT COUNT(*) FROM chunks WHERE zim=?", (n,)).fetchone()[0] for n in names}
    indexed = [n for n in names if counts[n] > 0] if with_index else []
    workdir = data_dir / TEMP / f"export-{uuid.uuid4().hex[:12]}"
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        index_info = None
        if indexed:
            share = sum(counts[n] for n in indexed) / max(1, index.chunk_count())
            need = int(Path(index.path).stat().st_size * share * 1.25) + (50 << 20)
            if free_bytes(data_dir) < need:
                raise BundleError(507, f"Exporting the index needs about {human(need)} of free space for a moment (it is built first, then sent); only {human(free_bytes(data_dir))} is free.")
            index_info = build_index_db(index.path, workdir / INDEX_DB, indexed)
        manifest = {
            "format": FORMAT, "app_version": __version__, "created": time.time(),
            "embedder": index_info["embedder"] if index_info else None, "dim": index_info["dim"] if index_info else None,
            "index_bytes": (workdir / INDEX_DB).stat().st_size if index_info else 0,
            "items": [{"name": z["name"], "title": z["title"] or z["name"], "zim_bytes": p.stat().st_size, "entries": z["entries"], "articles": z["articles"],
                       "index": ({"chunks": counts[z["name"]], **{k: (index.get_state(z["name"]) or {}).get(k) for k in ("articles", "status", "phase")}}
                                 if z["name"] in indexed else None)} for z, p in items],
        }
        manifest_bytes = dumps(manifest)
        members: list[tuple[str, int, Path | bytes]] = [(MANIFEST, len(manifest_bytes), manifest_bytes)]
        if index_info:
            members.append((INDEX_DB, manifest["index_bytes"], workdir / INDEX_DB))
        members += [(ZIM_PREFIX + z["name"], p.stat().st_size, p) for z, p in items]
        return Export(workdir, members, f"lorapedia-library-{time.strftime('%Y-%m-%d')}.tar", manifest)
    except BaseException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise


# ---- import ----------------------------------------------------------------------------------------------------------------------------


class _Reader:
    """A blocking file-like over chunks pushed from the web request (so the tar can be read as a stream in a worker thread)."""

    def __init__(self, q: "queue.Queue"):
        self.q, self.buf, self.eof = q, bytearray(), False

    def read(self, n: int) -> bytes:
        while len(self.buf) < n and not self.eof:
            item = self.q.get()
            if item is None:
                self.eof = True
            elif isinstance(item, BaseException):
                raise item
            else:
                self.buf += item
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


def _reference_names() -> set[str]:
    """Every table and index an index database is expected to have (taken from a fresh one, so it can never drift from the real schema)."""
    ref = Index(":memory:")
    ref.db.execute("CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding float[4])")
    names = {r[0] for r in ref.db.execute("SELECT name FROM sqlite_master")}
    ref.db.close()
    return names


def check_index_db(path: Path, expect_names: list[str], embedder: str, dim: int) -> None:
    """Refuse an index database that is not the shape LoRaPedia writes. It came from outside, and it is about to be read by the live database."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        con.enable_load_extension(True)
        sqlite_vec.load(con)
        con.enable_load_extension(False)
        rows = con.execute("SELECT type, name FROM sqlite_master").fetchall()
        expected = _reference_names()
        bad = [f"{t} {n}" for t, n in rows if t not in ("table", "index") or n not in expected]
        if bad:
            raise BundleError(400, f"The index in this bundle has something LoRaPedia does not write ({bad[0]}).")
        got = dict(con.execute("SELECT k, v FROM meta"))
        if got.get("embedder") != embedder or str(got.get("dim")) != str(dim):
            raise BundleError(400, "The index in this bundle does not match its manifest.")
        stray = con.execute(f"SELECT COUNT(*) FROM chunks WHERE zim NOT IN ({','.join('?' * len(expect_names))})", expect_names).fetchone()[0]
        if stray:
            raise BundleError(400, "The index in this bundle holds passages from files that are not in the bundle.")
    except sqlite3.DatabaseError as exc:
        raise BundleError(400, f"The index in this bundle is not a readable database ({exc}).") from exc
    finally:
        con.close()


def merge_index(dest_path: str, bundle_db: Path | None, zims: list[dict], replace: list[str]) -> dict:
    """Add the bundle's library entries (and index rows) to the live index in ONE transaction, on a connection of its own.

    zims: [{"name", "path", "title", "entries", "articles"}] as measured from the installed files. replace: names to drop first.
    Chunk ids from the bundle are shifted past the largest id in use, so vectors, full-text rows and passages keep pointing at each other."""
    con = sqlite3.connect(dest_path, timeout=300, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    result = {"chunks": {}}
    try:
        names = [z["name"] for z in zims]
        con.execute("BEGIN IMMEDIATE")
        for name in replace:
            remove_zim_rows(con, name)
        if bundle_db is not None:
            con.execute("ATTACH DATABASE ? AS src", (str(bundle_db),))      # only ever SELECTed from, after check_index_db
            src_emb = con.execute("SELECT v FROM src.meta WHERE k='embedder'").fetchone()
            src_dim = con.execute("SELECT v FROM src.meta WHERE k='dim'").fetchone()
            mine = con.execute("SELECT v FROM main.meta WHERE k='embedder'").fetchone()
            if src_emb and mine and mine[0] != src_emb[0]:
                raise BundleError(409, f"This computer's index was built with '{mine[0]}' and the bundle's with '{src_emb[0]}'. One index cannot hold both.")
            if src_emb and not mine:
                con.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks USING vec0(embedding float[{int(src_dim[0])}])")
                con.execute("INSERT OR REPLACE INTO meta VALUES ('embedder', ?)", (src_emb[0],))
                con.execute("INSERT OR REPLACE INTO meta VALUES ('dim', ?)", (src_dim[0],))
                if int(src_dim[0]) % 8 == 0:  # a new index starts with the compact copies that make search fast
                    con.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_bits USING vec0(embedding bit[{int(src_dim[0])}])")
                    con.execute("INSERT OR REPLACE INTO meta VALUES ('bits_ready', '1')")
            offset = con.execute("SELECT COALESCE(MAX(id), 0) FROM main.chunks").fetchone()[0]
            con.execute("INSERT INTO main.chunks(id, zim, entry_id, title, section, ord, text) "
                        "SELECT id + ?, zim, entry_id, title, section, ord, text FROM src.chunks", (offset,))
            con.execute("INSERT INTO chunks_fts(rowid, title, text) SELECT id + ?, title, text FROM src.chunks", (offset,))
            if src_emb:
                con.execute("INSERT INTO vec_chunks(rowid, embedding) SELECT rowid + ?, embedding FROM src.vec_chunks", (offset,))
                if keeps_bits(con):
                    con.execute("INSERT INTO vec_bits(rowid, embedding) SELECT rowid + ?, vec_quantize_binary(embedding) FROM src.vec_chunks", (offset,))
            con.execute("INSERT INTO main.index_state(zim, last_entry, articles, chunks, status, params, error, updated, phase, rest_from) "
                        "SELECT zim, last_entry, articles, chunks, CASE WHEN status IN ('running','paused') THEN 'idle' ELSE status END, "
                        "params, error, updated, phase, rest_from FROM src.index_state")
        for z in zims:
            con.execute("INSERT OR REPLACE INTO zims(name, path, title, entries, articles, added) VALUES (?,?,?,?,?,?)",
                        (z["name"], z["path"], z["title"], z["entries"], z["articles"], time.time()))
        for name in names:
            result["chunks"][name] = con.execute("SELECT COUNT(*) FROM main.chunks WHERE zim=?", (name,)).fetchone()[0]
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return result


class ImportJob:
    """One import, run in a thread while the web request streams the upload into it. `as_dict()` is what the page polls."""

    def __init__(self, data_dir: Path, target: dict, *, replace: bool, node_embedder: str | None, total: int | None):
        self.id = uuid.uuid4().hex[:12]
        self.data_dir, self.target, self.replace, self.node_embedder = data_dir, target, replace, node_embedder
        self.workdir = data_dir / TEMP / f"import-{self.id}"
        self.q: queue.Queue = queue.Queue(maxsize=8)
        self.lock = threading.Lock()
        self.phase, self.message, self.error, self.result = "receiving", "Receiving the bundle", None, None
        self.received, self.total, self.manifest = 0, total, None
        self.started, self.finished = time.time(), None
        self.dead = threading.Event()
        self.read_done = threading.Event()             # set when the whole upload has been read and checked, or the import failed first
        self.read_failure: tuple[int, str] | None = None   # a refusal found while receiving: the web request reports it at once
        self.error_status, self.fail = 400, None      # why it stopped, for the web request that is still sending (set before `dead`)
        self.thread = threading.Thread(target=self._run, name=f"import-{self.id}", daemon=True)

    # -- the web request side
    def start(self) -> None:
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.thread.start()

    def feed(self, chunk: bytes) -> None:
        while True:
            if self.dead.is_set():
                raise BundleError(self.error_status, self.fail or "The import stopped.")
            try:
                self.q.put(chunk, timeout=0.5)
                break
            except queue.Full:
                continue
        with self.lock:
            self.received += len(chunk)

    def end_feed(self) -> None:
        self._push(None)

    def abort(self, why: str) -> None:
        self._push(BundleError(400, why))

    def _push(self, item) -> None:
        while not self.dead.is_set():
            try:
                self.q.put(item, timeout=0.5)
                return
            except queue.Full:
                continue

    def wait(self, seconds: float = 10) -> None:
        """Block until the worker has finished and cleaned up (used before an error is reported, so the caller sees a settled job)."""
        self.thread.join(seconds)

    def as_dict(self) -> dict:
        with self.lock:
            return {"id": self.id, "phase": self.phase, "message": self.message, "error": self.error, "result": self.result,
                    "received": self.received, "total": self.total, "started": self.started, "finished": self.finished,
                    "items": [{"name": i["name"], "title": i["title"], "zim_bytes": i["zim_bytes"]} for i in (self.manifest or {}).get("items", [])]}

    @property
    def running(self) -> bool:
        with self.lock:
            return self.phase not in ("done", "error")

    def _set(self, phase: str, message: str) -> None:
        with self.lock:
            self.phase, self.message = phase, message

    # -- the worker thread
    def _run(self) -> None:
        # "done" and "error" are announced LAST, after the temporary folder is gone and the next transfer is allowed: a page that sees
        # either can immediately start another, and look at the disk, without racing this thread.
        final = ("done", "Done", None)
        try:
            try:
                self._receive()
            except BundleError as exc:
                self.read_failure = (exc.status, str(exc))
                raise
            self.read_done.set()
            self._verify()
            self._install()
        except BundleError as exc:
            self.error_status = exc.status
            final = ("error", self.message, str(exc))
        except BaseException as exc:  # noqa: BLE001  anything else is still reported, never left hanging
            log.exception("importing a bundle failed")
            final = ("error", self.message, f"The import failed ({exc.__class__.__name__}: {exc}).")
        finally:
            self.fail = final[2]
            self.dead.set()
            self.read_done.set()
            self._drain()
            shutil.rmtree(self.workdir, ignore_errors=True)
            with self.lock:
                self.phase, self.message, self.error = final
                self.finished = time.time()

    def _drain(self) -> None:
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass

    def _header(self, r: _Reader) -> tarfile.TarInfo | None:
        buf = r.read(BLOCK)
        if len(buf) < BLOCK:
            raise BundleError(400, "The bundle ends too soon (the upload was cut short?).")
        if not any(buf):
            return None
        try:
            ti = tarfile.TarInfo.frombuf(buf, "utf-8", "surrogateescape")
        except tarfile.TarError as exc:
            raise BundleError(400, "This is not a LoRaPedia bundle.") from exc
        if not ti.isreg() or ti.size < 0:
            raise BundleError(400, f"Unexpected entry '{ti.name}' in the bundle.")
        return ti

    def _small(self, r: _Reader, ti: tarfile.TarInfo) -> bytes:
        if ti.size > MAX_SMALL:
            raise BundleError(400, f"'{ti.name}' is far larger than it should be.")
        data = r.read(ti.size)
        r.read(padding(ti.size))
        return data

    def _file(self, r: _Reader, ti: tarfile.TarInfo, dest: Path) -> str:
        h, left = hashlib.sha256(), ti.size
        with open(dest, "wb") as f:
            while left:
                chunk = r.read(min(CHUNK, left))
                if not chunk:
                    raise BundleError(400, "The bundle ends too soon (the upload was cut short?).")
                h.update(chunk)
                f.write(chunk)
                left -= len(chunk)
        r.read(padding(ti.size))
        return h.hexdigest()

    def _receive(self) -> None:
        r = _Reader(self.q)
        ti = self._header(r)
        if ti is None or ti.name != MANIFEST:
            raise BundleError(400, "This is not a LoRaPedia library bundle (it does not start with a manifest).")
        try:
            manifest = json.loads(self._small(r, ti))
        except ValueError as exc:
            raise BundleError(400, "The bundle's manifest is not readable.") from exc
        self._check_manifest(manifest)
        with self.lock:
            self.manifest = manifest
        want = {ZIM_PREFIX + i["name"]: i["zim_bytes"] for i in manifest["items"]}
        if manifest["index_bytes"]:
            want[INDEX_DB] = manifest["index_bytes"]
        sums: dict[str, str] = {}
        files: dict[str, Path] = {}
        while True:
            ti = self._header(r)
            if ti is None:
                raise BundleError(400, "The bundle has no checksums at its end (it is incomplete).")
            if ti.name == CHECKSUMS:
                try:
                    claimed = json.loads(self._small(r, ti))["sha256"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise BundleError(400, "The bundle's checksums are not readable.") from exc
                break
            if ti.name not in want or ti.name in files or ti.size != want[ti.name]:
                raise BundleError(400, f"Unexpected or wrongly sized item '{ti.name}' in the bundle.")
            self._set("receiving", f"Receiving {ti.name.removeprefix(ZIM_PREFIX)}")
            path = self.workdir / ("index.db" if ti.name == INDEX_DB else ti.name.removeprefix(ZIM_PREFIX))
            sums[ti.name] = self._file(r, ti, path)
            files[ti.name] = path
        while r.read(CHUNK):   # the empty blocks that end the tar; also lets the web request finish
            pass
        missing = [n for n in want if n not in files]
        if missing:
            raise BundleError(400, f"The bundle is missing '{missing[0]}'.")
        self._set("checking", "Checking the files")
        for name, digest in sums.items():
            if not isinstance(claimed, dict) or claimed.get(name) != digest:
                raise BundleError(400, f"'{name}' did not arrive intact (its checksum is wrong). Try the transfer again.")
        self.files = files

    def _check_manifest(self, m) -> None:
        if not isinstance(m, dict) or m.get("format") != FORMAT:
            raise BundleError(400, f"This bundle has a different format ({m.get('format') if isinstance(m, dict) else '?'}); this LoRaPedia reads format {FORMAT}.")
        items = m.get("items")
        if not isinstance(items, list) or not 0 < len(items) <= 500:
            raise BundleError(400, "The bundle lists no library entries.")
        seen = set()
        for i in items:
            ok = (isinstance(i, dict) and isinstance(i.get("name"), str) and ZIM_NAME.match(i["name"]) and isinstance(i.get("zim_bytes"), int) and i["zim_bytes"] > 0
                  and isinstance(i.get("title"), str))
            if not ok or i["name"] in seen:
                raise BundleError(400, "The bundle's list of library entries is not valid.")
            seen.add(i["name"])
        ib = m.get("index_bytes")
        if not isinstance(ib, int) or ib < 0 or (ib and not (isinstance(m.get("embedder"), str) and isinstance(m.get("dim"), int) and m["dim"] > 0
                                                             and any(isinstance(i.get("index"), dict) for i in items))):
            raise BundleError(400, "The bundle's index description is not valid.")
        names = [i["name"] for i in items]
        clash = [n for n in names if n in self.target["zims"]]
        if clash and not self.replace:
            raise BundleError(409, f"Already in this library: {', '.join(clash)}. Choose “Replace” to overwrite them with the bundle's copy.")
        if ib:
            keep = sum(c for n, c in self.target["chunks"].items() if not (n in clash))
            if self.target["embedder"] not in (None, m["embedder"]) and keep > 0:
                raise BundleError(409, f"This computer's search index was built with “{self.target['embedder']}” and the bundle's with “{m['embedder']}”. "
                                       "One index cannot hold both: remove the other library entries first, or export the bundle from a node using the same search model.")
        need = sum(i["zim_bytes"] for i in items) + 2 * ib + (64 << 20)
        have = free_bytes(self.data_dir)
        if need > have:
            raise BundleError(507, f"Not enough free disk space: the import needs about {human(need)} (the files, plus the index twice while it is merged), and {human(have)} is free.")

    def _verify(self) -> None:
        m = self.manifest
        self.measured = []
        for i in m["items"]:
            path = self.files[ZIM_PREFIX + i["name"]]
            try:
                reader = ZimReader(str(path))
                if reader.entry_count <= 0:
                    raise ValueError("no entries")
                self.measured.append({"name": i["name"], "title": reader.metadata("Title", i["title"]) or i["title"], "entries": reader.entry_count,
                                      "articles": reader.estimate_articles()})
            except Exception as exc:  # noqa: BLE001
                raise BundleError(400, f"'{i['name']}' in the bundle is not a readable Wikipedia (ZIM) file ({exc.__class__.__name__}).") from exc
        if m["index_bytes"]:
            check_index_db(self.files[INDEX_DB], [i["name"] for i in m["items"] if i.get("index")], m["embedder"], m["dim"])

    def _install(self) -> None:
        m = self.manifest
        zim_dir = self.data_dir / "zim"
        zim_dir.mkdir(parents=True, exist_ok=True)
        self._set("installing", "Putting the Wikipedia files in place")
        zims = []
        for z in self.measured:
            dest = zim_dir / z["name"]
            os.replace(self.files[ZIM_PREFIX + z["name"]], dest)
            zims.append({**z, "path": str(dest.resolve())})
        self._set("indexing", "Adding the search index" if m["index_bytes"] else "Adding the library entries")
        replace = [z["name"] for z in zims if z["name"] in self.target["zims"]]
        done = merge_index(self.target["index_path"], self.files.get(INDEX_DB), zims, replace)
        with self.lock:
            self.result = {"added": [z["name"] for z in zims if z["name"] not in replace], "replaced": replace, "chunks": done["chunks"],
                           "embedder": m["embedder"] if m["index_bytes"] else None,
                           "matches_settings": (m["embedder"] == self.node_embedder) if m["index_bytes"] else None, "node_embedder": self.node_embedder}


def cleanup_stale(data_dir: Path) -> None:
    """Temporary export/import folders left by a crash or a closed browser tab."""
    shutil.rmtree(data_dir / TEMP, ignore_errors=True)

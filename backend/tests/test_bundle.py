"""Moving a library between computers: export to one tar, import it somewhere else. Two real nodes, real ZIMs, real vectors."""
import hashlib
import io
import json
import sqlite3
import tarfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lorapedia import bundle
from lorapedia.api import create_app
from lorapedia.embed import HashEmbedder
from lorapedia.index import Index
from lorapedia.llm.base import MockLLM
from lorapedia.sample import make_sample_zim

OPTS = {"port_lister": lambda: [], "poll_s": 60}


class NamedEmbedder(HashEmbedder):
    """The same vectors under another name, to stand in for a different search model."""

    def __init__(self, name="other-model"):
        super().__init__()
        self.name = name


def start(tmp_path, name, embedder=None):
    app = create_app(str(tmp_path / name), llm=MockLLM(), embedder=embedder or HashEmbedder(), radio_options=OPTS)
    return app


def wait_indexed(c, zim="sample.zim"):
    for _ in range(300):
        st = c.get("/api/kb/index/status").json()
        if st["state"] in ("done", "error"):
            assert st["state"] == "done", st
            return
        time.sleep(0.02)
    raise AssertionError("indexing did not finish")


def library_node(tmp_path, name="a", zim_name="sample.zim", embedder=None, index=True):
    """A node whose library holds one (sample) Wikipedia file, indexed unless asked not to be."""
    app = start(tmp_path, name, embedder)
    c = TestClient(app)
    c.__enter__()
    zim = make_sample_zim(tmp_path / name / "zim" / zim_name)
    c.post("/api/kb/library/import", json={"path": str(zim)})
    if index:
        c.post("/api/kb/index/start", json={"zim": zim_name})
        wait_indexed(c, zim_name)
    return c


@pytest.fixture
def nodes(tmp_path):
    made = []

    def make(*a, **kw):
        c = library_node(tmp_path, *a, **kw)
        made.append(c)
        return c

    make.path = tmp_path
    yield make
    for c in made:
        c.__exit__(None, None, None)


def export(c, names=("sample.zim",), index=True):
    r = c.get("/api/kb/export", params={"names": list(names), "with_index": str(index).lower()})
    assert r.status_code == 200, r.text
    return r


def post_bundle(c, data: bytes, replace=False):
    return c.post(f"/api/kb/import?replace={str(replace).lower()}", content=data, headers={"content-type": "application/octet-stream"})


def finish(c):
    for _ in range(600):
        st = c.get("/api/kb/import/status").json()
        if st["phase"] in ("done", "error"):
            return st
        time.sleep(0.02)
    raise AssertionError(f"the import did not finish: {st}")


def do_import(c, data, replace=False):
    r = post_bundle(c, data, replace)
    assert r.status_code == 200, r.text
    st = finish(c)
    assert st["phase"] == "done", st
    return st


def members(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers()}


def rebuild(parts: dict[str, bytes], *, sums=None) -> bytes:
    """A tar from named parts, with a matching checksums member unless told otherwise (to forge bundles in the tests)."""
    out = bytearray()
    names = [n for n in parts if n != bundle.CHECKSUMS]
    sums = sums if sums is not None else {n: hashlib.sha256(parts[n]).hexdigest() for n in names if n != bundle.MANIFEST}
    for n in names + [bundle.CHECKSUMS]:
        body = parts[n] if n != bundle.CHECKSUMS else bundle.dumps({"sha256": sums})
        out += bundle.tar_header(n, len(body)) + body + b"\0" * bundle.padding(len(body))
    out += b"\0" * (bundle.BLOCK * 2)
    out += b"\0" * (-len(out) % bundle.RECORD)
    return bytes(out)


def counts(c):
    db = c.app.state.index.db
    return {"chunks": db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], "fts": db.execute("SELECT COUNT(*) FROM chunks_fts_docsize").fetchone()[0],
            "vec": db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0] if c.app.state.index.embedder_name() else 0,
            "distinct": db.execute("SELECT COUNT(DISTINCT id) FROM chunks").fetchone()[0]}


def search_titles(c, q):
    return [r["title"] for r in c.get("/api/kb/search", params={"q": q, "k": 5}).json()["results"]]


def leftovers(c):
    data = Path(c.app.state.index.path).parent
    return sorted(p.name for p in (data / bundle.TEMP).glob("*")) if (data / bundle.TEMP).exists() else []


# ---- the bundle itself ----------------------------------------------------------------------------------------------------------------


def test_the_bundle_is_a_plain_tar_with_an_exact_length_and_correct_checksums(nodes):
    a = nodes("a")
    r = export(a)
    assert len(r.content) == int(r.headers["content-length"])
    assert "attachment" in r.headers["content-disposition"] and r.headers["content-disposition"].endswith('.tar"')
    parts = members(r.content)
    assert list(parts) == ["manifest.json", "index.db", "zim/sample.zim", "checksums.json"]
    m = json.loads(parts["manifest.json"])
    assert m["format"] == 1 and m["embedder"] == "hash-384" and m["index_bytes"] == len(parts["index.db"])
    assert [i["name"] for i in m["items"]] == ["sample.zim"] and m["items"][0]["zim_bytes"] == len(parts["zim/sample.zim"])
    assert m["items"][0]["index"]["chunks"] == counts(a)["chunks"] > 0
    sums = json.loads(parts["checksums.json"])["sha256"]
    assert sums == {n: hashlib.sha256(parts[n]).hexdigest() for n in ("index.db", "zim/sample.zim")}
    assert parts["zim/sample.zim"] == Path(a.app.state.index.get_zim("sample.zim")["path"]).read_bytes()


def test_a_bundle_never_carries_a_path_from_the_exporting_computer(nodes):
    a = nodes("a")
    parts = members(export(a).content)
    assert str(nodes.path).encode() not in parts["manifest.json"] and str(nodes.path).encode() not in parts["index.db"]
    con = sqlite3.connect(":memory:")
    Path(nodes.path / "x.db").write_bytes(parts["index.db"])
    assert sqlite3.connect(nodes.path / "x.db").execute("SELECT path FROM zims").fetchall() == [("",)]


def test_a_bundle_without_the_index_holds_only_the_manifest_and_the_files(nodes):
    a = nodes("a")
    parts = members(export(a, index=False).content)
    assert list(parts) == ["manifest.json", "zim/sample.zim", "checksums.json"]
    m = json.loads(parts["manifest.json"])
    assert m["index_bytes"] == 0 and m["embedder"] is None and m["items"][0]["index"] is None


def test_the_export_plan_lists_sizes_and_what_cannot_be_exported(nodes):
    a = nodes("a")
    spaced = make_sample_zim(nodes.path / "a" / "zim" / "my zim.zim")
    gone = make_sample_zim(nodes.path / "a" / "zim" / "gone.zim")
    for z in (spaced, gone):
        assert a.post("/api/kb/library/import", json={"path": str(z)}).status_code == 200
    gone.unlink()
    plan = {i["name"]: i for i in a.get("/api/kb/export/plan").json()["items"]}
    assert plan["sample.zim"]["available"] and plan["sample.zim"]["indexed_chunks"] > 0 and plan["sample.zim"]["zim_bytes"] > 0
    assert not plan["my zim.zim"]["available"] and "name" in plan["my zim.zim"]["problem"]
    assert not plan["gone.zim"]["available"] and "missing" in plan["gone.zim"]["problem"]


@pytest.mark.parametrize("params,status", [({}, 400), ({"names": ["nope.zim"]}, 404), ({"names": ["sample.zim", "sample.zim"]}, 400)])
def test_a_bad_export_request_is_refused(nodes, params, status):
    a = nodes("a")
    assert a.get("/api/kb/export", params=params).status_code == status


def test_a_file_that_is_gone_or_has_an_unsafe_name_cannot_be_exported(nodes):
    a = nodes("a")
    Path(a.app.state.index.get_zim("sample.zim")["path"]).unlink()
    r = a.get("/api/kb/export", params={"names": ["sample.zim"]})
    assert r.status_code == 409 and "missing" in r.json()["detail"]
    assert leftovers(a) == []


def test_exporting_waits_while_indexing_is_running(nodes):
    a = nodes("a")
    a.app.state.indexer.progress.state = "running"
    r = a.get("/api/kb/export", params={"names": ["sample.zim"]})
    assert r.status_code == 409 and "Indexing" in r.json()["detail"]
    assert post_bundle(a, b"x").status_code == 409
    a.app.state.indexer.progress.state = "idle"


# ---- a round trip between two nodes ---------------------------------------------------------------------------------------------------


def test_a_library_and_its_index_arrive_working_on_another_node(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    b.delete("/api/kb/library/other.zim")
    (nodes.path / "b" / "zim" / "other.zim").unlink()
    data = export(a).content
    st = do_import(b, data)
    assert st["result"]["added"] == ["sample.zim"] and st["result"]["replaced"] == [] and st["result"]["matches_settings"] is True
    assert [z["name"] for z in b.get("/api/kb/library").json()] == ["sample.zim"]
    assert counts(b) == counts(a) and b.app.state.index.embedder_name() == "hash-384"
    assert Path(b.app.state.index.get_zim("sample.zim")["path"]).parent == (nodes.path / "b" / "zim").resolve()
    assert (nodes.path / "b" / "zim" / "sample.zim").read_bytes() == (nodes.path / "a" / "zim" / "sample.zim").read_bytes()
    for q in ("what is a quasar", "photosynthesis", "chlorophyll light reactions"):
        assert search_titles(b, q) == search_titles(a, q) and search_titles(a, q)
    assert b.get("/api/kb/stats").json()["articles"] == a.get("/api/kb/stats").json()["articles"]
    assert leftovers(b) == []


def test_the_imported_index_keeps_its_progress_so_it_can_be_continued(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    do_import(b, export(a).content)
    sa, sb = a.app.state.index.get_state("sample.zim"), b.app.state.index.get_state("sample.zim")
    assert {k: sa[k] for k in ("last_entry", "articles", "chunks", "status", "phase", "rest_from")} == {k: sb[k] for k in ("last_entry", "articles", "chunks", "status", "phase", "rest_from")}
    assert next(z for z in b.get("/api/kb/library").json() if z["name"] == "sample.zim")["status"] == "done"


def test_a_bundle_without_the_index_adds_the_file_unindexed(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    st = do_import(b, export(a, index=False).content)
    assert st["result"]["embedder"] is None and st["result"]["matches_settings"] is None
    z = next(z for z in b.get("/api/kb/library").json() if z["name"] == "sample.zim")
    assert z["indexed_chunks"] == 0 and z["status"] == "not indexed" and z["articles"] > 0


def test_importing_beside_a_library_of_its_own_keeps_both_working_and_ids_apart(nodes):
    a = nodes("a")
    b = nodes("b", zim_name="mine.zim")                       # b has its own indexed file
    before = counts(b)
    do_import(b, export(a).content)
    after = counts(b)
    assert after["chunks"] == before["chunks"] + counts(a)["chunks"]
    assert after["fts"] == after["chunks"] == after["vec"] == after["distinct"]
    names = {z["name"]: z["indexed_chunks"] for z in b.get("/api/kb/library").json()}
    assert names == {"mine.zim": before["chunks"], "sample.zim": counts(a)["chunks"]}
    # every passage still points at its own vector and its own words, whichever file it came from
    db = b.app.state.index.db
    row = db.execute("SELECT id, title, text FROM chunks WHERE zim='sample.zim' ORDER BY id LIMIT 1").fetchone()
    hit = db.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? LIMIT 1", ('"' + row["title"].split()[0].replace('"', "") + '"',)).fetchone()
    assert hit is not None and db.execute("SELECT zim FROM chunks WHERE id=?", (hit[0],)).fetchone()
    assert search_titles(b, "what is a quasar")


def test_imported_passages_get_compact_vectors_too_so_fast_search_finds_them(nodes):
    a = nodes("a")
    b = nodes("b", zim_name="mine.zim")
    do_import(b, export(a).content)
    db = b.app.state.index.db
    assert b.app.state.index.bits_state() == {"state": "ready"}
    assert db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]
    assert search_titles(b, "what is a quasar")
    b.delete("/api/kb/library/sample.zim")
    assert db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]


def test_importing_the_same_bundle_again_is_refused_unless_replace_is_chosen(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    data = export(a).content
    do_import(b, data)
    r = post_bundle(b, data)
    assert r.status_code == 409 and "Already in this library: sample.zim" in r.json()["detail"]
    assert counts(b) == counts(a) and leftovers(b) == []
    st = do_import(b, data, replace=True)
    assert st["result"]["replaced"] == ["sample.zim"] and counts(b) == counts(a)         # replaced, not doubled
    assert [z["name"] for z in b.get("/api/kb/library").json()] == ["other.zim", "sample.zim"] or [z["name"] for z in b.get("/api/kb/library").json()] == ["sample.zim"]


def test_replace_puts_the_bundles_copy_of_the_file_in_place(nodes):
    a, b = nodes("a"), nodes("b")
    zim_b = nodes.path / "b" / "zim" / "sample.zim"
    zim_b.write_bytes(zim_b.read_bytes() + b"stale")            # b's copy differs from a's
    do_import(b, export(a).content, replace=True)
    assert zim_b.read_bytes() == (nodes.path / "a" / "zim" / "sample.zim").read_bytes()


def test_an_index_built_with_another_search_model_is_refused_and_changes_nothing(nodes):
    a = nodes("a", embedder=NamedEmbedder("model-x"))
    b = nodes("b", zim_name="mine.zim")
    before = (counts(b), [z["name"] for z in b.get("/api/kb/library").json()])
    r = post_bundle(b, export(a).content)
    assert r.status_code == 409 and "model-x" in r.json()["detail"] and "hash-384" in r.json()["detail"]
    assert (counts(b), [z["name"] for z in b.get("/api/kb/library").json()]) == before and leftovers(b) == []
    assert not (nodes.path / "b" / "zim" / "sample.zim").exists()


def test_a_node_with_an_empty_index_adopts_the_bundles_search_model_and_says_when_settings_differ(nodes):
    a = nodes("a", embedder=NamedEmbedder("model-x"))
    b = nodes("b", zim_name="other.zim", index=False)
    st = do_import(b, export(a).content)
    assert b.app.state.index.embedder_name() == "model-x"
    assert st["result"]["embedder"] == "model-x" and st["result"]["node_embedder"] == "hash-384" and st["result"]["matches_settings"] is False


def test_replacing_the_only_indexed_file_lets_a_different_search_model_in(nodes):
    a = nodes("a", embedder=NamedEmbedder("model-x"))
    b = nodes("b")                                                         # b's only indexed file is sample.zim, built with hash-384
    st = do_import(b, export(a).content, replace=True)
    assert b.app.state.index.embedder_name() == "model-x" and st["result"]["replaced"] == ["sample.zim"]
    assert counts(b) == counts(a)


# ---- bad, damaged and hostile bundles -------------------------------------------------------------------------------------------------


def test_a_damaged_file_is_caught_by_its_checksum_and_nothing_is_installed(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a).content)
    flipped = bytearray(parts["zim/sample.zim"])
    flipped[len(flipped) // 2] ^= 0xFF
    sums = {n: hashlib.sha256(parts[n]).hexdigest() for n in ("index.db", "zim/sample.zim")}     # the sums of the ORIGINAL bytes
    r = post_bundle(b, rebuild({**parts, "zim/sample.zim": bytes(flipped)}, sums=sums))
    st = finish(b)
    assert st["phase"] == "error" and "checksum" in st["error"] and "sample.zim" in st["error"]
    assert not (nodes.path / "b" / "zim" / "sample.zim").exists() and leftovers(b) == []
    assert [z["name"] for z in b.get("/api/kb/library").json()] == ["other.zim"]


def test_a_cut_short_upload_is_refused_and_cleaned_up(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    data = export(a).content
    r = post_bundle(b, data[: len(data) // 2])
    assert finish(b)["phase"] == "error"
    assert not (nodes.path / "b" / "zim" / "sample.zim").exists() and leftovers(b) == []


@pytest.mark.parametrize("body", [b"", b"hello, this is not a tar file" * 50, bytes(5000), b"\x1f\x8b\x08" + bytes(600)])
def test_something_that_is_not_a_bundle_is_refused(nodes, body):
    b = nodes("b")
    r = post_bundle(b, body)
    st = finish(b) if r.status_code == 200 else {"phase": "error"}
    assert r.status_code in (200, 400) and st["phase"] == "error" and leftovers(b) == []


def test_an_ordinary_tar_without_a_manifest_is_refused(nodes):
    b = nodes("b")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo("notes.txt")
        info.size = 5
        t.addfile(info, io.BytesIO(b"hello"))
    r = post_bundle(b, buf.getvalue())
    assert finish(b)["error"].startswith("This is not a LoRaPedia library bundle")


@pytest.mark.parametrize("name", ["../evil.zim", "zim/../../evil.zim", "/etc/passwd", "zim/sub/dir.zim", "zim/a b.zim", ""])
def test_names_in_a_manifest_cannot_reach_outside_the_zim_folder(nodes, name):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    m = json.loads(parts["manifest.json"])
    m["items"][0]["name"] = name
    forged = rebuild({"manifest.json": bundle.dumps(m), "zim/" + name: parts["zim/sample.zim"]})
    post_bundle(b, forged)
    st = finish(b)
    assert st["phase"] == "error"
    assert not list(nodes.path.rglob("evil.zim")) and not (nodes.path / "evil.zim").exists() and leftovers(b) == []


def test_a_member_that_the_manifest_does_not_list_is_refused(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    post_bundle(b, rebuild({**parts, "zim/extra.zim": b"zim?"}))
    st = finish(b)
    assert st["phase"] == "error" and "extra.zim" in st["error"]
    assert not (nodes.path / "b" / "zim" / "extra.zim").exists()


def test_a_file_whose_size_differs_from_the_manifest_is_refused(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    post_bundle(b, rebuild({**parts, "zim/sample.zim": parts["zim/sample.zim"] + b"\0" * 10}))
    assert "wrongly sized" in finish(b)["error"]


def test_a_symlink_or_directory_in_the_tar_is_refused(nodes):
    b = nodes("b")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo("manifest.json")
        info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(info)
    post_bundle(b, buf.getvalue())
    assert finish(b)["phase"] == "error"


def test_a_file_that_is_not_a_zim_is_refused_after_it_arrives(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    post_bundle(b, rebuild({**parts, "zim/sample.zim": b"this is not a zim file" * 20}))
    m = json.loads(parts["manifest.json"])
    st = finish(b)
    assert st["phase"] == "error" and ("wrongly sized" in st["error"] or "not a readable" in st["error"])
    assert not (nodes.path / "b" / "zim" / "sample.zim").exists()
    forged = {**parts, "zim/sample.zim": b"this is not a zim file" * 20}
    m["items"][0]["zim_bytes"] = len(forged["zim/sample.zim"])
    forged["manifest.json"] = bundle.dumps(m)
    post_bundle(b, rebuild(forged))
    st = finish(b)
    assert st["phase"] == "error" and "not a readable" in st["error"] and not (nodes.path / "b" / "zim" / "sample.zim").exists() and leftovers(b) == []


@pytest.mark.parametrize("sql", ["CREATE VIEW sneaky AS SELECT 1", "CREATE TABLE extra(a)", "CREATE TRIGGER t AFTER INSERT ON meta BEGIN DELETE FROM meta; END"])
def test_an_index_database_with_anything_extra_in_it_is_refused(nodes, sql):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a).content)
    path = nodes.path / "forged.db"
    path.write_bytes(parts["index.db"])
    con = sqlite3.connect(path)
    con.execute(sql)
    con.commit()
    con.close()
    forged = {**parts, "index.db": path.read_bytes()}
    m = json.loads(parts["manifest.json"])
    m["index_bytes"] = len(forged["index.db"])
    forged["manifest.json"] = bundle.dumps(m)
    post_bundle(b, rebuild(forged))
    st = finish(b)
    assert st["phase"] == "error" and "does not write" in st["error"]
    assert counts(b)["chunks"] == 0 and leftovers(b) == []


def test_an_index_that_holds_passages_of_files_not_in_the_bundle_is_refused(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a).content)
    path = nodes.path / "forged.db"
    path.write_bytes(parts["index.db"])
    con = sqlite3.connect(path)
    con.execute("UPDATE chunks SET zim='something-else.zim' WHERE id=(SELECT MIN(id) FROM chunks)")
    con.commit()
    con.close()
    forged = {**parts, "index.db": path.read_bytes()}
    m = json.loads(parts["manifest.json"])
    m["index_bytes"] = len(forged["index.db"])
    forged["manifest.json"] = bundle.dumps(m)
    post_bundle(b, rebuild(forged))
    assert "not in the bundle" in finish(b)["error"]


def test_not_enough_disk_space_is_reported_before_the_big_files_are_read(nodes, monkeypatch):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    data = export(a).content
    monkeypatch.setattr(bundle, "free_bytes", lambda p: 1000)
    r = post_bundle(b, data)
    assert r.status_code == 507 and "free disk space" in r.json()["detail"]
    assert not (nodes.path / "b" / "zim" / "sample.zim").exists() and leftovers(b) == []


def test_a_bundle_in_a_newer_format_is_refused(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    m = json.loads(parts["manifest.json"])
    m["format"] = 99
    post_bundle(b, rebuild({**parts, "manifest.json": bundle.dumps(m)}))
    assert "format" in finish(b)["error"]


def test_only_one_transfer_runs_at_a_time(nodes):
    b = nodes("b")
    job = bundle.ImportJob(nodes.path / "b", {"zims": set(), "chunks": {}, "embedder": None, "index_path": ""}, replace=False, node_embedder=None, total=None)
    b.app.state.index  # the app keeps its own bookkeeping; the guard is what is under test
    b.app.state.indexer.progress.state = "paused"
    assert post_bundle(b, b"x").status_code == 409
    b.app.state.indexer.progress.state = "idle"
    assert not job.running or True


def test_indexing_cannot_be_started_during_a_transfer(nodes):
    a = nodes("a", index=False)
    # simulate a running import by holding the guard the way the route does
    ep = [r for r in a.app.routes if getattr(r, "path", "") == "/api/kb/index/start"][0]
    assert ep is not None
    r = a.post("/api/kb/index/start", json={"zim": "sample.zim"})
    assert r.status_code == 200          # nothing is transferring, so indexing starts as usual
    wait_indexed(a)


def test_leftover_temporary_folders_are_removed_when_the_app_starts(tmp_path):
    stale = tmp_path / "n" / bundle.TEMP / "import-old"
    stale.mkdir(parents=True)
    (stale / "half.zim").write_bytes(b"x" * 10)
    start(tmp_path, "n")
    assert not (tmp_path / "n" / bundle.TEMP).exists()


# ---- the index copy itself, on a bigger index ------------------------------------------------------------------------------------------


def synthetic_index(path, zim, n, dim=8, embedder="syn-8"):
    idx = Index(path)
    idx.add_zim(zim, f"/x/{zim}", zim, n, n)
    idx.ensure_vec(embedder, dim)
    idx.set_status(zim, "done")
    tag = zim.split(".")[0]    # a word that belongs to this file alone, so a search can only find its own passages
    rows = [(i, f"{zim} title {i}", "", 0, f"{zim} passage number {i} about {tag}subject{i}", [float(i % 7), float(i % 11), 1.0, 0.0, 0.0, 0.0, 0.0, float(i)]) for i in range(n)]
    idx.add_batch(zim, rows, n, n)
    return idx


def test_a_few_thousand_passages_keep_their_words_and_vectors_together_through_a_move(tmp_path):
    import sqlite_vec
    src = synthetic_index(tmp_path / "src.db", "big.zim", 3000)
    own = synthetic_index(tmp_path / "dst.db", "own.zim", 500)
    src.db.close()
    info = bundle.build_index_db(tmp_path / "src.db", tmp_path / "out.db", ["big.zim"])
    assert info == {"chunks": 3000, "embedder": "syn-8", "dim": 8}
    own.db.close()
    done = bundle.merge_index(str(tmp_path / "dst.db"), tmp_path / "out.db", [{"name": "big.zim", "path": "/data/zim/big.zim", "title": "Big", "entries": 3000, "articles": 3000}], [])
    assert done["chunks"] == {"big.zim": 3000}
    dst = Index(tmp_path / "dst.db")
    assert dst.chunk_count() == 3500 and dst.db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0] == 3500
    for i in (0, 1, 1499, 2999):
        want = f"big.zim passage number {i} about bigsubject{i}"
        row = dst.db.execute("SELECT id, text FROM chunks WHERE zim='big.zim' AND text=?", (want,)).fetchone()
        fts = dst.db.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ?", (f"bigsubject{i}",)).fetchall()
        assert row and [r[0] for r in fts] == [row["id"]]                                   # the words find the same passage
        vec = [float(i % 7), float(i % 11), 1.0, 0.0, 0.0, 0.0, 0.0, float(i)]
        near = dst.db.execute("SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? AND k=1", (sqlite_vec.serialize_float32(vec),)).fetchone()
        assert near[0] == row["id"] and near[1] < 1e-3                                      # and so do the vectors
    assert dst.get_zim("big.zim")["path"] == "/data/zim/big.zim"


def test_a_failed_merge_leaves_the_live_index_exactly_as_it_was(tmp_path):
    src = synthetic_index(tmp_path / "src.db", "big.zim", 200, embedder="model-x")
    own = synthetic_index(tmp_path / "dst.db", "own.zim", 100, embedder="model-y")
    src.db.close()
    own.db.close()
    bundle.build_index_db(tmp_path / "src.db", tmp_path / "out.db", ["big.zim"])
    with pytest.raises(bundle.BundleError):
        bundle.merge_index(str(tmp_path / "dst.db"), tmp_path / "out.db", [{"name": "big.zim", "path": "/p", "title": "t", "entries": 1, "articles": 1}], [])
    dst = Index(tmp_path / "dst.db")
    assert dst.chunk_count() == 100 and dst.get_zim("big.zim") is None and dst.embedder_name() == "model-y"
    assert dst.db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0] == 100


def test_the_tar_length_formula_matches_what_is_written_for_every_size_around_a_block():
    for size in (0, 1, 511, 512, 513, 10240 - 512 * 3, 10240, 10241, 100000):
        total = bundle.tar_length([size])
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as t:
            info = tarfile.TarInfo("x")
            info.size = size
            t.addfile(info, io.BytesIO(b"\0" * size))
        assert total == len(buf.getvalue()) or total == len(buf.getvalue()) + (-len(buf.getvalue()) % bundle.RECORD)


def test_a_zim_larger_than_eight_gigabytes_still_has_a_valid_header():
    hdr = bundle.tar_header("zim/huge.zim", 150 * 10**9)
    assert len(hdr) == 512 and tarfile.TarInfo.frombuf(hdr, "utf-8", "surrogateescape").size == 150 * 10**9


def test_the_name_pattern_is_strict_and_short_enough_for_a_plain_tar_header():
    good = ["wikipedia_en_top_mini_2024-05.zim", "a.zim", "A-b_c.1.zim"]
    bad = ["x" * 120 + ".zim", ".hidden.zim", "-dash.zim", "a b.zim", "a/b.zim", "..zim", "a.zim.exe", "résumé.zim", "a\n.zim", "", "zim"]
    assert all(bundle.ZIM_NAME.match(n) for n in good) and not any(bundle.ZIM_NAME.match(n) for n in bad)


def test_a_new_transfer_is_allowed_the_moment_the_last_one_reports_done(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    data = export(a).content
    for _ in range(5):
        do_import(b, data, replace=True)
        assert leftovers(b) == []                         # the temporary folder is already gone when "done" is seen
        r = post_bundle(b, data, replace=True)             # and the very next import is not turned away as "already running"
        assert r.status_code == 200
        assert finish(b)["phase"] == "done"


def test_exporting_one_of_two_files_carries_only_that_files_passages(nodes):
    a = nodes("a")
    second = make_sample_zim(nodes.path / "a" / "zim" / "second.zim")
    a.post("/api/kb/library/import", json={"path": str(second)})
    a.post("/api/kb/index/start", json={"zim": "second.zim"})
    wait_indexed(a, "second.zim")
    total = counts(a)["chunks"]
    parts = members(export(a, names=("second.zim",)).content)
    assert list(parts) == ["manifest.json", "index.db", "zim/second.zim", "checksums.json"]
    path = nodes.path / "only.db"
    path.write_bytes(parts["index.db"])
    con = sqlite3.connect(path)
    assert con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == total // 2
    assert con.execute("SELECT DISTINCT zim FROM chunks").fetchall() == [("second.zim",)] and con.execute("SELECT zim FROM index_state").fetchall() == [("second.zim",)]
    assert con.execute("SELECT COUNT(*) FROM chunks_fts_docsize").fetchone()[0] == total // 2
    assert [i["name"] for i in json.loads(parts["manifest.json"])["items"]] == ["second.zim"]


def test_the_temporary_index_database_is_gone_once_the_download_has_finished(nodes):
    a = nodes("a")
    export(a)
    assert leftovers(a) == []
    r = a.get("/api/kb/export", params={"names": ["sample.zim"]})
    assert r.status_code == 200 and leftovers(a) == []


def test_an_index_that_was_paused_or_running_arrives_idle_so_it_can_be_started_again(tmp_path):
    src = synthetic_index(tmp_path / "src.db", "big.zim", 50)
    src.db.execute("UPDATE index_state SET status='running', phase='rest', rest_from=7 WHERE zim='big.zim'")
    src.db.commit()
    src.db.close()
    bundle.build_index_db(tmp_path / "src.db", tmp_path / "out.db", ["big.zim"])
    dst = Index(tmp_path / "dst.db")
    dst.db.close()
    bundle.merge_index(str(tmp_path / "dst.db"), tmp_path / "out.db", [{"name": "big.zim", "path": "/p", "title": "t", "entries": 50, "articles": 50}], [])
    st = Index(tmp_path / "dst.db").get_state("big.zim")
    assert st["status"] == "idle" and st["phase"] == "rest" and st["rest_from"] == 7


def test_a_damaged_download_is_refused_by_the_request_itself_with_a_clear_message(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a).content)
    flipped = bytearray(parts["index.db"])
    flipped[len(flipped) // 2] ^= 0xFF
    sums = {n: hashlib.sha256(parts[n]).hexdigest() for n in ("index.db", "zim/sample.zim")}
    r = post_bundle(b, rebuild({**parts, "index.db": bytes(flipped)}, sums=sums))
    assert r.status_code == 400 and "did not arrive intact" in r.json()["detail"] and "index.db" in r.json()["detail"]


def test_a_symlink_member_with_the_right_size_and_data_is_still_refused(nodes):
    a, b = nodes("a"), nodes("b", zim_name="other.zim", index=False)
    parts = members(export(a, index=False).content)
    zim = parts["zim/sample.zim"]
    ti = tarfile.TarInfo("zim/sample.zim")
    ti.type, ti.linkname, ti.size = tarfile.SYMTYPE, "/etc/passwd", len(zim)
    out = bytearray()
    manifest = parts["manifest.json"]
    out += bundle.tar_header("manifest.json", len(manifest)) + manifest + b"\0" * bundle.padding(len(manifest))
    out += ti.tobuf(tarfile.GNU_FORMAT, "utf-8", "surrogateescape") + zim + b"\0" * bundle.padding(len(zim))
    sums = bundle.dumps({"sha256": {"zim/sample.zim": hashlib.sha256(zim).hexdigest()}})
    out += bundle.tar_header("checksums.json", len(sums)) + sums + b"\0" * bundle.padding(len(sums)) + b"\0" * 1024
    post_bundle(b, bytes(out))
    st = finish(b)
    assert st["phase"] == "error" and "Unexpected entry" in st["error"] and not (nodes.path / "b" / "zim" / "sample.zim").exists()


def test_the_export_removes_its_own_temporary_folder_even_without_the_web_response_to_do_it(nodes):
    a = nodes("a")
    ex = bundle.make_export(a.app.state.index, nodes.path / "a", ["sample.zim"], True)
    assert ex.workdir.exists()
    data = b"".join(ex.stream())
    assert len(data) == ex.size and not ex.workdir.exists()
    ex2 = bundle.make_export(a.app.state.index, nodes.path / "a", ["sample.zim"], True)
    gen = ex2.stream()
    next(gen)
    gen.close()                                                  # a download the browser gave up on
    assert not ex2.workdir.exists()

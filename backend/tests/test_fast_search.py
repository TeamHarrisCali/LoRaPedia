"""Fast vector search: a compact (one bit per number) copy ranks the library, the best few hundred are re-checked exactly."""

import asyncio
import random

import pytest
import sqlite_vec

from lorapedia import index as index_mod
from lorapedia.index import Index

DIM = 64


def vec(rng: random.Random) -> list[float]:
    v = [rng.gauss(0, 1) for _ in range(DIM)]
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v]


def fill(idx: Index, n: int, seed: int = 1, start: int = 0, zim: str = "z.zim") -> list[list[float]]:
    rng, vectors = random.Random(seed), []
    idx.add_zim(zim, "/x", "t", n, n) if idx.get_zim(zim) is None else None
    rows = []
    for i in range(n):
        v = vec(rng)
        vectors.append(v)
        rows.append((start + i, f"Title {start + i}", "", 0, f"text {start + i}", v))
    idx.add_batch(zim, rows, start + n - 1, n)
    return vectors


def exact_top(vectors, q, n):
    def cos(a, b):
        return sum(x * y for x, y in zip(a, b))
    return sorted(range(1, len(vectors) + 1), key=lambda i: -cos(vectors[i - 1], q))[:n]


def old_style(idx: Index) -> None:
    """Make the index look like one built before the compact copies existed."""
    idx.db.execute("DROP TABLE vec_bits")
    idx.db.execute("DELETE FROM meta WHERE k IN ('bits_ready','bits_upto','bits_next')")
    idx.db.commit()


@pytest.fixture
def idx(tmp_path):
    index = Index(tmp_path / "index.db")
    index.ensure_vec("test", DIM)
    return index


def test_a_new_index_keeps_compact_copies_and_searches_with_them(idx):
    vectors = fill(idx, 120)
    assert idx.bits_state() == {"state": "ready"}
    assert idx.db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == 120
    q = vec(random.Random(99))
    hits = idx.vec_search(q, 10)
    assert [cid for cid, _ in hits] == exact_top(vectors, q, 10)  # fewer vectors than candidates (300): nothing is missed
    best = hits[0]
    assert best[1] == pytest.approx(sum(x * y for x, y in zip(vectors[best[0] - 1], q)), abs=1e-5)  # exact score, not an estimate


def test_the_compact_path_is_the_one_used(idx, monkeypatch):
    fill(idx, 50)
    monkeypatch.setattr(Index, "_vec_search_bits", lambda *a, **k: [(7, 0.5)])
    assert idx.vec_search(vec(random.Random(3)), 5) == [(7, 0.5)]


def test_conversion_of_an_older_index_gives_the_same_answers(idx, monkeypatch):
    monkeypatch.setattr(index_mod, "BITS_BATCH_CHUNKS", 1)
    monkeypatch.setattr(index_mod, "BITS_MIN_CANDIDATES", 3000)  # re-check everything, so the comparison tests the conversion, not recall
    vectors = fill(idx, 2600)  # three vec0 chunks
    q = vec(random.Random(5))
    old_style(idx)
    assert idx.bits_state()["state"] == "building"
    before = idx.vec_search(q, 20)  # until the conversion finishes, the exact vectors are searched
    assert [c for c, _ in before] == exact_top(vectors, q, 20)
    assert idx.build_bits() == "ready"
    assert idx.bits_state() == {"state": "ready"}
    assert idx.db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == 2600
    after = idx.vec_search(q, 20)
    assert [c for c, _ in after] == [c for c, _ in before]


def test_conversion_can_stop_and_resume_and_keeps_rows_added_meanwhile(idx, monkeypatch):
    monkeypatch.setattr(index_mod, "BITS_BATCH_CHUNKS", 1)
    fill(idx, 2600)
    old_style(idx)
    calls = {"n": 0}

    def stop_after_one():
        calls["n"] += 1
        return calls["n"] > 1

    assert idx.build_bits(stop_after_one) == "stopped"
    state = idx.bits_state()
    assert state["state"] == "building" and 0 < state["done"] <= state["total"]
    fill(idx, 100, seed=2, start=5000)  # indexing carries on while the conversion is paused: these must not be converted twice
    assert idx.build_bits() == "ready"
    assert idx.db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == 2700
    assert idx.db.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0] == 2700


def test_a_conversion_that_misses_rows_is_not_used(idx, monkeypatch):
    fill(idx, 20)
    old_style(idx)
    idx.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS vec_bits USING vec0(embedding bit[64])")
    idx.db.execute("INSERT INTO vec_bits(rowid, embedding) VALUES (999, vec_quantize_binary(?))",
                   (sqlite_vec.serialize_float32([0.1] * DIM),))  # an extra row that has no stored vector
    idx.db.commit()
    assert idx.build_bits() == "mismatch"
    assert idx.bits_state()["state"] == "building"  # searches keep using the exact vectors


def test_removing_a_library_entry_removes_its_compact_vectors(idx):
    fill(idx, 40)
    fill(idx, 10, seed=4, start=100, zim="other.zim")
    idx.remove_zim("z.zim")
    assert idx.db.execute("SELECT COUNT(*) FROM vec_bits").fetchone()[0] == 10
    idx.remove_zim("other.zim")
    assert idx.embedder_name() is None
    assert idx.db.execute("SELECT 1 FROM sqlite_master WHERE name='vec_bits'").fetchone() is None
    idx.ensure_vec("test", DIM)  # a new embedder can be chosen again, and starts with compact copies
    assert idx.bits_state() == {"state": "ready"}


def test_exact_vector_is_read_from_storage(idx):
    vectors = fill(idx, 1500)
    for rid in (1, 700, 1024, 1025, 1500):
        got = Index._exact_vector(idx.reader(), rid, DIM)
        assert got == sqlite_vec.serialize_float32(vectors[rid - 1])


def test_searching_from_worker_threads_does_not_trip_the_shared_connection(idx):
    vectors = fill(idx, 140)

    async def go():
        qs = [vec(random.Random(s)) for s in range(12)]
        return await asyncio.gather(*(asyncio.to_thread(idx.vec_search, q, 5) for q in qs)), qs

    results, qs = asyncio.run(go())
    for hits, q in zip(results, qs):
        assert [c for c, _ in hits] == exact_top(vectors, q, 5)


def test_chunk_count_is_cached_briefly_and_refreshed_by_writes(idx):
    fill(idx, 30)
    assert idx.chunk_count() == 30 and idx.stats()["chunks"] == 30
    fill(idx, 5, seed=8, start=500)
    assert idx.chunk_count() == 35
    assert idx.has_chunks()


def test_stats_say_how_fast_search_is(idx):
    fill(idx, 10)
    assert idx.stats()["fast_search"] == {"state": "ready"}

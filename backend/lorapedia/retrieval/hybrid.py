"""Hybrid retrieval: BM25 (FTS5) + vector KNN, fused with RRF, then lightly reranked."""

import asyncio
import logging
import re

from ..embed import Embedder
from ..index import Index
from .base import _STOP, Chunk, DemoRetriever, Retriever

log = logging.getLogger(__name__)
_WORD = re.compile(r"[a-z0-9]+")

CANDIDATES = 60  # per signal, before fusion
RRF_K = 60
MIN_VEC_COS = 0.35  # a vector-only hit below this similarity is noise, not evidence
MAX_PER_ARTICLE = 2  # keep the final context diverse
FOCUS_BOOST = 0.8  # an article named by the question's subject ("capital of Japan" -> Japan) outranks look-alikes
_FOCUS = re.compile(r"\b(?:of|in|for|on|about)\s+(?:the\s+|a\s+|an\s+)?([a-z0-9][a-z0-9 .'&-]*?)\s*[?.!]*\s*$")
_PAREN = re.compile(r"\s*\([^)]*\)")


def _stem(word: str) -> str:
    """Crude plural folding so 'quasars' matches 'quasar' during rerank (FTS5 uses porter)."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def query_terms(query: str) -> list[str]:
    words = _WORD.findall(query.lower())
    terms = [w for w in words if w not in _STOP and len(w) > 1]
    return terms or words


def focus_phrase(query: str) -> str:
    """The subject of an "attribute of subject" question: "capital of Japan" -> "japan", "largest city in Canada" -> "canada".

    The answer to such a question lives in the article about the subject (or the attribute's own article), but plain ranking
    prefers whichever pages repeat the words most, for example every Japanese city for "capital of Japan". "" if there is no
    such shape; then ranking is unchanged.
    """
    m = _FOCUS.search(query.strip().lower())
    return m.group(1).strip() if m else ""


def _plain_title(title: str) -> str:
    return _PAREN.sub("", title).strip().lower()


def fts_match(terms: list[str]) -> str:
    return " OR ".join(f'"{t}"' for t in terms)


class HybridRetriever:
    def __init__(self, index: Index, embedder: Embedder) -> None:
        self.index, self.embedder = index, embedder

    async def search(self, query: str, k: int) -> list[Chunk]:
        terms = query_terms(query)
        if not terms:
            return []
        # The database work runs in worker threads: on a big library it takes seconds, and the web server must keep answering.
        fts_ids = await asyncio.to_thread(self.index.fts_search, fts_match(terms), CANDIDATES)

        vec_hits: list[tuple[int, float]] = []
        stored = await asyncio.to_thread(self.index.embedder_name)
        if stored == self.embedder.name:
            try:
                (qvec,) = await self.embedder.embed([query], query=True)
                vec_hits = await asyncio.to_thread(self.index.vec_search, qvec, CANDIDATES)
            except Exception as exc:  # embedder down: degrade to keyword-only rather than fail
                log.warning("vector search skipped: %s", exc)
        elif stored:
            log.warning("index built with %s but %s is configured; vector search disabled", stored, self.embedder.name)

        fts_rank = {cid: r for r, cid in enumerate(fts_ids, 1)}
        vec_rank = {cid: r for r, (cid, _) in enumerate(vec_hits, 1)}
        vec_cos = dict(vec_hits)
        # Vector-only candidates must clear a similarity floor; keyword hits always qualify.
        pool = set(fts_rank) | {c for c, cos in vec_cos.items() if cos >= MIN_VEC_COS}
        rows = await asyncio.to_thread(self.index.get_chunks, list(pool))

        qstems = {_stem(t) for t in terms}
        focus = focus_phrase(query)
        scored: list[tuple[float, int, dict]] = []
        for cid in pool:
            row = rows.get(cid)
            if row is None:
                continue
            rrf = sum(1 / (RRF_K + r[cid]) for r in (fts_rank, vec_rank) if cid in r)
            title_words = {_stem(w) for w in _WORD.findall(row["title"].lower())}
            text_words = {_stem(w) for w in _WORD.findall(row["text"].lower())} | title_words
            title_hit = len(qstems & title_words) / len(qstems)
            coverage = len(qstems & text_words) / len(qstems)
            # A keyword-only hit (no vector support) matching half or fewer of a multi-word question is noise,
            # e.g. "how big is Antarctica" matching "big" in football pages. Without embeddings we cannot
            # tell, so this only applies when the vector side is working.
            vec_supported = vec_cos.get(cid, 0.0) >= MIN_VEC_COS
            if vec_hits and not vec_supported and len(qstems) >= 2 and title_hit == 0 and coverage <= 0.5:
                continue
            # Rerank: fused rank (scaled to ~0..2) + title match + query-term coverage + lead bonus.
            score = rrf * RRF_K + 1.0 * title_hit + 0.5 * coverage + (0.15 if row["ord"] == 0 else 0.0)
            if focus and _plain_title(row["title"]) == focus:
                score += FOCUS_BOOST
            scored.append((score, cid, {"fts_rank": fts_rank.get(cid), "vec_rank": vec_rank.get(cid),
                                        "vec_cos": round(vec_cos[cid], 3) if cid in vec_cos else None,
                                        "rrf": round(rrf, 4), "title_hit": round(title_hit, 2),
                                        "coverage": round(coverage, 2)}))
        scored.sort(key=lambda t: -t[0])

        out: list[Chunk] = []
        per_article: dict[str, int] = {}
        for score, cid, detail in scored:
            row = rows[cid]
            if per_article.get(row["title"], 0) >= MAX_PER_ARTICLE:
                continue
            per_article[row["title"]] = per_article.get(row["title"], 0) + 1
            out.append(Chunk(row["title"], row["text"], round(score, 3), row["section"], detail))
            if len(out) >= k:
                break
        return out


class RoutingRetriever:
    """Hybrid search over the real index once it has content; the built-in demo corpus before that."""

    def __init__(self, index: Index, embedder_getter, demo: Retriever | None = None) -> None:
        self.index, self._embedder, self.demo = index, embedder_getter, demo or DemoRetriever()

    @property
    def mode(self) -> str:
        return "index" if self.index.has_chunks() else "demo"

    async def search(self, query: str, k: int) -> list[Chunk]:
        if not await asyncio.to_thread(self.index.has_chunks):
            return await self.demo.search(query, k)
        return await HybridRetriever(self.index, self._embedder()).search(query, k)

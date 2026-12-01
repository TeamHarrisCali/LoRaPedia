"""What the panel needs to show the passage behind each source when it is hovered: the kept passages carry their text, section and score."""
from fastapi.testclient import TestClient

from lorapedia.api import create_app
from lorapedia.config import Settings
from lorapedia.embed import HashEmbedder
from lorapedia.engine import Engine
from lorapedia.llm.base import MockLLM
from lorapedia.radio.base import Packet
from lorapedia.radio.simulator import SimulatorRadio
from lorapedia.retrieval.base import Chunk
from lorapedia.store import Store

PASSAGE = Chunk("Quasar", "A quasar is an extremely luminous active galactic nucleus powered by a black hole.", 2.5, section="Overview")


class Library:
    async def search(self, query, k):
        return [PASSAGE]


async def test_a_logged_answer_keeps_each_passage_with_its_text_section_and_score():
    s = Settings(send_delay_s=0, rate_limit_queries=0, spam_guard=False)

    async def nap(_):
        return None

    eng = Engine(settings=lambda: s, radio=SimulatorRadio(), llm=MockLLM(), retriever=Library(), store=Store(), sleep=nap)
    await eng.submit(Packet("!a1b2c3d4", "N", "what is a quasar?", True))
    await eng.process(eng.queue.get_nowait())
    row = eng.store.recent_queries(1)[0]
    assert row["sources"] == ["Quasar"]
    assert row["debug"]["chunks"] == [{"title": "Quasar", "text": PASSAGE.text, "score": 2.5, "section": "Overview"}]


def test_the_try_it_box_returns_the_passage_text_too(tmp_path):
    app = create_app(str(tmp_path), llm=MockLLM(), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    with TestClient(app, base_url="http://localhost") as c:
        c.post("/api/demo/seed")
        r = c.post("/api/model/try", json={"question": "what is a quasar?"}).json()
        assert r["chunks"] and all(set(ch) >= {"title", "section", "score", "text"} for ch in r["chunks"])
        assert any("quasar" in ch["text"].lower() for ch in r["chunks"])

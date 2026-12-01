"""The source tag at the end of a radio reply, the ?source command, and the reference-only notice in ?help and ?about."""
import pytest

from lorapedia import engine as engine_mod
from lorapedia.config import Settings
from lorapedia.engine import ABOUT_TEXT, HELP_TEXT, NOT_FOUND, Engine
from lorapedia.fitter import byte_len
from lorapedia.llm.base import MockLLM
from lorapedia.radio.base import Packet
from lorapedia.radio.simulator import SimulatorRadio
from lorapedia.retrieval.base import Chunk, DemoRetriever
from lorapedia.store import Store

A, B = "!a1b2c3d4", "!b2c3d4e5"


class FixedRetriever:
    def __init__(self, chunks):
        self.chunks = chunks

    async def search(self, query, k):
        return self.chunks[:k]


class Says:
    def __init__(self, text):
        self.text = text

    async def generate(self, system, user, *, temperature, max_tokens):
        return self.text


def make(llm=None, retriever=None, library_state="complete", **settings):
    s = Settings(send_delay_s=0, rate_limit_queries=0, **settings)

    async def nap(_):
        return None

    eng = Engine(settings=lambda: s, radio=SimulatorRadio(), llm=llm or MockLLM(), retriever=retriever or DemoRetriever(), store=Store(), sleep=nap,
                 library_state=lambda: library_state)
    return eng


def pkt(text, sender=A):
    return Packet(sender, "N", text, True)


async def ask(eng, text, sender=A):
    before = len(eng.radio.sent)
    outcome = await eng.submit(pkt(text, sender))
    while not eng.queue.empty():
        await eng.process(eng.queue.get_nowait())
    return outcome, [m.text for m in eng.radio.sent[before:]]


# ---- the source tag -------------------------------------------------------------------------------------------------------------------------


async def test_a_library_answer_ends_with_the_article_it_came_from():
    eng = make()
    _, replies = await ask(eng, "what is a quasar?")
    assert len(replies) == 1 and replies[0].endswith("[src:Quasar]") and byte_len(replies[0]) <= 200


async def test_the_tag_can_be_switched_off():
    eng = make(source_tag=False)
    _, replies = await ask(eng, "what is a quasar?")
    assert "[src:" not in replies[0] and "quasar" in replies[0].lower()


@pytest.mark.parametrize("llm,library_state", [(Says("not found"), "complete"), (Says("Paris is the capital."), "none")])
async def test_an_answer_that_is_not_from_the_library_gets_no_tag(llm, library_state):
    eng = make(llm=llm, retriever=FixedRetriever([]), library_state=library_state)
    _, replies = await ask(eng, "what is the capital of Atlantis?")
    assert replies == [NOT_FOUND] or all("[src:" not in r for r in replies)


async def test_a_guess_from_the_models_memory_gets_no_tag_and_keeps_its_warning():
    eng = make(llm=Says("Paris."), retriever=FixedRetriever([]), library_state="complete")
    _, replies = await ask(eng, "what is the capital of France?")
    assert replies and replies[0].startswith("[AI memory - may be wrong]") and all("[src:" not in r for r in replies)


async def test_a_mesh_answer_gets_no_tag():
    eng = make()
    eng.mesh_ask = type("M", (), {"answer": staticmethod(lambda q: "8 nodes are around.")})()
    _, replies = await ask(eng, "how many nodes are around?")
    assert replies == ["8 nodes are around."]


async def test_a_long_answer_keeps_its_parts_within_the_limit_and_the_tag_is_on_the_last_one():
    long = "Photosynthesis lets plants turn light into sugar. " * 12
    chunks = [Chunk("Photosynthesis", "Photosynthesis lets plants turn light into sugar.", 1.0)]
    eng = make(llm=Says(long), retriever=FixedRetriever(chunks))
    _, replies = await ask(eng, "what is photosynthesis?")
    assert len(replies) > 1 and all(byte_len(r) <= 200 for r in replies)
    assert replies[-1].endswith("[src:Photosynthesis]") and all("[src:" not in r for r in replies[:-1])


async def test_the_tag_never_pushes_a_reply_over_the_limit_whatever_the_limit_is():
    chunks = [Chunk("Quasar", "A quasar is a bright galactic core.", 1.0)]
    for limit in (233, 200, 120, 80, 60, 50):
        eng = make(llm=Says("A quasar is an extremely luminous active galactic nucleus powered by a supermassive black hole at the centre."),
                   retriever=FixedRetriever(chunks), byte_limit=limit, multipart_enabled=False)
        _, replies = await ask(eng, "what is a quasar?")
        assert all(byte_len(r) <= limit for r in replies), (limit, replies)


async def test_a_long_or_foreign_title_is_cut_by_bytes_not_characters():
    title = "Übergangsmetall-Komplexverbindungen und ihre Anwendungen"
    chunks = [Chunk(title, "Komplexe sind Verbindungen.", 1.0)]
    eng = make(llm=Says("Komplexe sind Verbindungen."), retriever=FixedRetriever(chunks))
    _, replies = await ask(eng, "was sind komplexe?")
    tag = replies[0][replies[0].index("[src:"):]
    assert byte_len(tag) <= len("[src:]") + engine_mod.SOURCE_TITLE_BYTES and tag.endswith("]")


# ---- ?source -------------------------------------------------------------------------------------------------------------------------------


async def test_source_command_names_the_articles_behind_the_last_answer():
    eng = make()
    _, replies = await ask(eng, "?source")
    assert "Ask me a question first" in replies[0]
    await ask(eng, "what is a quasar?")
    _, replies = await ask(eng, "?source")
    assert replies[0].startswith("Source: ") and "Quasar" in replies[0] and byte_len(replies[0]) <= 200


async def test_source_command_works_even_with_the_tag_off_and_says_so_when_there_is_none():
    eng = make(source_tag=False, llm=Says("not found"), retriever=FixedRetriever([Chunk("Quasar", "x", 1.0)]))
    await ask(eng, "what is a quasar?")
    _, replies = await ask(eng, "?source")
    assert "did not come from the library" in replies[0]
    eng2 = make(source_tag=False)
    await ask(eng2, "what is a quasar?")
    assert "Quasar" in (await ask(eng2, "?source"))[1][0]


async def test_each_person_has_their_own_last_source_and_reset_forgets_it():
    eng = make()
    await ask(eng, "what is a quasar?", A)
    assert "Ask me a question first" in (await ask(eng, "?source", B))[1][0]
    await ask(eng, "?reset", A)
    assert "Ask me a question first" in (await ask(eng, "?source", A))[1][0]


async def test_only_the_newest_two_hundred_senders_are_remembered():
    eng = make()
    for i in range(205):
        eng._remember_sources(f"!{i:08x}", ["Quasar"])
    assert len(eng._last_sources) == 200 and "!00000000" not in eng._last_sources and "!000000cc" in eng._last_sources


# ---- the reference-only notice ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [HELP_TEXT, ABOUT_TEXT])
def test_the_notice_fits_in_one_message_and_says_what_it_must(text):
    assert byte_len(text) <= 200 and "emergenc" in text.lower()


async def test_help_and_about_are_answered_and_about_names_the_decisions_it_is_not_for():
    eng = make()
    assert (await ask(eng, "?help"))[1] == [HELP_TEXT]
    (about,) = (await ask(eng, "?about"))[1]
    assert about == ABOUT_TEXT and all(w in about.lower() for w in ("medical", "legal", "electrical", "wrong"))


async def test_help_lists_the_new_commands():
    assert "?about" in HELP_TEXT and "?source" in HELP_TEXT


def test_with_source_leaves_the_answer_alone_when_there_is_no_room_for_both():
    assert Engine._with_source(["A short answer."], "Quasar", 20) == ["A short answer."]          # 20 bytes: no room for an answer AND a tag
    assert Engine._with_source(["A short answer."], "Quasar", 30) == ["A short answer. [src:Quasar]"]  # exactly enough
    assert Engine._with_source(["A short answer."], "Quasar", 60) == ["A short answer. [src:Quasar]"]
    assert Engine._with_source(["x" * 55], "Quasar", 60)[0].endswith(" [src:Quasar]") and byte_len(Engine._with_source(["x" * 55], "Quasar", 60)[0]) <= 60

"""A split answer goes out one message at a time: the next part waits for the radio to report the previous one delivered."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from lorapedia.api import create_app
from lorapedia.config import Settings
from lorapedia.embed import HashEmbedder
from lorapedia.engine import Engine
from lorapedia.radio.base import Packet
from lorapedia.radio.simulator import SimulatorRadio
from lorapedia.retrieval.base import Chunk
from lorapedia.store import Store

A = "!a1b2c3d4"
LONG = "A quasar is an extremely bright galactic core powered by a black hole. " * 8


class AirRadio:
    """Like a real radio: every send gets a packet id (what the acknowledgement will name)."""
    node_id = "!00510000"

    def __init__(self):
        self.sent, self.ids = [], []

    async def send_text(self, text, to, channel, hop_limit):
        self.sent.append(text)
        self.ids.append(100 + len(self.sent))
        return self.ids[-1]


class Says:
    def __init__(self, text):
        self.text = text

    async def generate(self, system, user, *, temperature, max_tokens):
        return self.text


class Library:
    async def search(self, query, k):
        return [Chunk("Quasar", "A quasar is bright.", 1.0)]


def make(radio=None, wait_for=asyncio.wait_for, **settings):
    settings.setdefault("ack_wait_s", 5)
    settings.setdefault("send_retries", 0)  # these tests are about the wait; retries have their own file
    s = Settings(send_delay_s=0, rate_limit_queries=0, spam_guard=False, query_rewrite=False, max_parts=3, **settings)

    async def nap(_):
        return None

    eng = Engine(settings=lambda: s, radio=radio or AirRadio(), llm=Says(LONG), retriever=Library(), store=Store(), sleep=nap, wait_for=wait_for)
    return eng


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


async def start(eng):
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    return asyncio.create_task(eng.process(eng.queue.get_nowait()))


def ack(eng, packet_id, state="delivered"):
    eng.store.delivery_update(packet_id, state)  # what the app does when the radio reports
    eng.delivery_changed(packet_id, state)


async def test_the_next_part_waits_for_the_previous_one_to_be_delivered():
    eng = make()
    task = await start(eng)
    await settle()
    assert len(eng.radio.sent) == 1 and eng.radio.sent[0].startswith("(1/")  # part 1 only: nothing more until it is acknowledged
    ack(eng, eng.radio.ids[0])
    await settle()
    assert len(eng.radio.sent) == 2 and eng.radio.sent[1].startswith("(2/")
    ack(eng, eng.radio.ids[1])
    await asyncio.wait_for(task, 5)
    assert [t[:4] for t in eng.radio.sent] == ["(1/3", "(2/3", "(3/3"] and not eng._ack_events


async def test_an_acknowledgement_for_another_message_does_not_release_the_next_part():
    eng = make()
    task = await start(eng)
    await settle()
    ack(eng, 99999)
    await settle()
    assert len(eng.radio.sent) == 1
    ack(eng, eng.radio.ids[0])
    await settle()
    ack(eng, eng.radio.ids[1])
    await asyncio.wait_for(task, 5)


async def test_a_failed_delivery_stops_the_rest_and_holds_it_for_more():
    eng = make()
    task = await start(eng)
    await settle()
    ack(eng, eng.radio.ids[0], "failed")
    await asyncio.wait_for(task, 5)
    assert len(eng.radio.sent) == 1
    assert [p[:4] for p in eng._more[A]] == ["(2/3", "(3/3"]  # nothing is lost: ?more sends it when the person is back
    await eng.submit(Packet(A, "N", "?more", True))
    await eng.process(eng.queue.get_nowait())
    assert eng.radio.sent[-1].startswith("(2/3")


async def test_no_acknowledgement_in_time_stops_the_rest_too():
    async def timed_out(awaitable, seconds):
        awaitable.close()
        raise asyncio.TimeoutError

    eng = make(wait_for=timed_out)
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await eng.process(eng.queue.get_nowait())
    assert len(eng.radio.sent) == 1 and len(eng._more[A]) == 2


async def test_the_timeout_is_the_setting():
    seen = []

    async def spy(awaitable, seconds):
        seen.append(seconds)
        awaitable.close()
        raise asyncio.TimeoutError

    eng = make(wait_for=spy, ack_wait_s=17)
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await eng.process(eng.queue.get_nowait())
    assert seen == [17]


async def test_a_message_heard_being_passed_on_counts_when_the_wait_runs_out():
    async def timed_out_after_relay(awaitable, seconds):
        awaitable.close()
        raise asyncio.TimeoutError

    eng = make(wait_for=timed_out_after_relay)
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    task = asyncio.create_task(eng.process(eng.queue.get_nowait()))
    await settle()
    # the first wait timed out before any relay report: held. Now the same thing with a relay report that arrived during the wait:
    await task
    assert len(eng.radio.sent) == 1
    eng2 = make(wait_for=timed_out_after_relay)
    orig = eng2._wait_for_ack

    async def relayed_first(packet_id, seconds):
        eng2.delivery_changed(packet_id, "relayed")
        return await orig(packet_id, seconds)

    eng2._wait_for_ack = relayed_first
    await eng2.submit(Packet(A, "N", "what is a quasar?", True))
    await eng2.process(eng2.queue.get_nowait())
    assert len(eng2.radio.sent) == 3  # "relayed" is evidence enough to carry on


async def test_an_already_known_delivery_does_not_wait():
    eng = make(wait_for=lambda a, s: (_ for _ in ()).throw(AssertionError("must not wait")))
    eng.store.delivery_sent(7, A, part=0)
    eng.store.delivery_update(7, "delivered")
    assert await eng._wait_for_ack(7, 5) == "delivered"


async def test_with_the_setting_off_all_parts_go_out_at_once():
    eng = make(wait_for_ack=False)
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await asyncio.wait_for(eng.process(eng.queue.get_nowait()), 5)
    assert len(eng.radio.sent) == 3 and A not in eng._more


async def test_a_radio_with_no_acknowledgements_never_waits():
    radio = SimulatorRadio()
    eng = make(radio=radio, wait_for=lambda a, s: (_ for _ in ()).throw(AssertionError("must not wait")))
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await eng.process(eng.queue.get_nowait())
    assert len(radio.sent) == 3


async def test_a_one_message_answer_does_not_wait():
    eng = make(wait_for=lambda a, s: (_ for _ in ()).throw(AssertionError("must not wait")))
    eng._settings = lambda: Settings(send_delay_s=0, rate_limit_queries=0, spam_guard=False, query_rewrite=False, max_parts=1)
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await eng.process(eng.queue.get_nowait())
    assert len(eng.radio.sent) == 1


def test_the_app_tells_the_engine_what_the_radio_reported(tmp_path):
    app = create_app(str(tmp_path), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    with TestClient(app, base_url="http://localhost"):
        got = []
        app.state.engine.delivery_changed = lambda pid, state: got.append((pid, state))
        app.state.radio._on_delivery(41, "delivered", None)
        assert got == [(41, "delivered")]


def test_the_settings_have_sensible_limits():
    assert Settings().wait_for_ack is True and Settings().ack_wait_s == 60
    with pytest.raises(ValueError):
        Settings(ack_wait_s=1)

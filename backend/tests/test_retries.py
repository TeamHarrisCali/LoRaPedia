"""A part that is not acknowledged is sent again, a little further through the mesh, before the rest is given up on."""
import asyncio

import pytest

from lorapedia.config import Settings
from lorapedia.engine import Engine
from lorapedia.radio.base import Packet
from lorapedia.retrieval.base import Chunk
from lorapedia.store import Store

A = "!a1b2c3d4"
LONG = "A quasar is an extremely bright galactic core powered by a black hole. " * 8


class AirRadio:
    node_id = "!00510000"

    def __init__(self):
        self.sent, self.ids, self.hops = [], [], []

    async def send_text(self, text, to, channel, hop_limit):
        self.sent.append(text)
        self.hops.append(hop_limit)
        self.ids.append(100 + len(self.sent))
        return self.ids[-1]


class Says:
    async def generate(self, system, user, *, temperature, max_tokens):
        return LONG


class Library:
    async def search(self, query, k):
        return [Chunk("Quasar", "A quasar is bright.", 1.0)]


class Script:
    """Stands in for the wait: for each attempt (in order) say what the radio reports during it: "delivered", "failed", "relayed" or None (silence)."""

    def __init__(self, eng, outcomes):
        self.eng, self.outcomes, self.calls = eng, list(outcomes), 0

    async def __call__(self, awaitable, seconds):
        awaitable.close()
        outcome = self.outcomes[min(self.calls, len(self.outcomes) - 1)]
        self.calls += 1
        if outcome is None:
            raise asyncio.TimeoutError
        self.eng.delivery_changed(self.eng.radio.ids[-1], outcome)
        self.eng.store.delivery_update(self.eng.radio.ids[-1], outcome)
        if outcome == "relayed":
            raise asyncio.TimeoutError  # only a relay was heard: the wait runs out
        return None


def make(outcomes, **settings):
    base = {"send_delay_s": 0, "max_parts": 3, "ack_wait_s": 5, **settings}
    s = Settings(rate_limit_queries=0, spam_guard=False, query_rewrite=False, **base)
    pauses = []

    async def nap(d):
        pauses.append(d)

    eng = Engine(settings=lambda: s, radio=AirRadio(), llm=Says(), retriever=Library(), store=Store(), sleep=nap)
    eng._wait_for = Script(eng, outcomes)
    eng.pauses = pauses
    return eng


async def run(eng):
    await eng.submit(Packet(A, "N", "what is a quasar?", True))
    await asyncio.wait_for(eng.process(eng.queue.get_nowait()), 5)


def parts_sent(eng):
    return [t[:4] for t in eng.radio.sent]


async def test_an_unacknowledged_part_is_sent_again_and_the_answer_carries_on_when_a_retry_is_heard():
    eng = make([None, "delivered", "delivered", "delivered"], send_retries=2)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(1/3", "(2/3", "(3/3"]  # part 1 twice, then the rest
    assert eng.radio.sent[0] == eng.radio.sent[1]  # the same text
    assert A not in eng._more


async def test_each_retry_raises_the_hop_limit_up_to_seven():
    eng = make([None], send_retries=5, hop_limit=5, retry_hop_step=1)
    await run(eng)
    assert eng.radio.hops == [5, 6, 7, 7, 7, 7]  # six tries in all, never above 7


async def test_a_step_of_zero_keeps_the_hop_limit():
    eng = make([None], send_retries=2, hop_limit=3, retry_hop_step=0)
    await run(eng)
    assert eng.radio.hops == [3, 3, 3]


async def test_a_bigger_step_reaches_further_faster():
    eng = make([None], send_retries=2, hop_limit=2, retry_hop_step=3)
    await run(eng)
    assert eng.radio.hops == [2, 5, 7]


async def test_after_every_try_the_rest_is_held_for_more_and_nothing_else_is_sent():
    eng = make([None], send_retries=2)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(1/3", "(1/3"]
    assert [p[:4] for p in eng._more[A]] == ["(2/3", "(3/3"]


async def test_a_failed_report_is_retried_like_silence():
    eng = make(["failed", "delivered", "delivered", "delivered"], send_retries=1)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(1/3", "(2/3", "(3/3"]


async def test_a_neighbour_heard_passing_it_on_is_not_retried():
    eng = make(["relayed", "delivered", "delivered"], send_retries=2)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(2/3", "(3/3"]


async def test_the_last_part_is_retried_too_and_nothing_is_held_for_it():
    eng = make(["delivered", "delivered", None, None, None], send_retries=2)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(2/3", "(3/3", "(3/3", "(3/3"]
    assert A not in eng._more and eng.radio.hops[-3:] == [3, 4, 5]


async def test_with_no_retries_the_last_part_is_sent_once_and_not_waited_for():
    eng = make(["delivered", "delivered", "delivered"], send_retries=0)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(2/3", "(3/3"] and eng._wait_for.calls == 2  # parts 1 and 2 were waited for, part 3 was not


async def test_nothing_is_resent_with_the_wait_turned_off():
    eng = make([None], send_retries=3, wait_for_ack=False)
    await run(eng)
    assert parts_sent(eng) == ["(1/3", "(2/3", "(3/3"] and eng._wait_for.calls == 0


async def test_an_answer_in_one_message_is_never_waited_for_or_resent():
    eng = make([None], send_retries=3, max_parts=1)
    await run(eng)
    assert len(eng.radio.sent) == 1 and eng._wait_for.calls == 0


async def test_there_is_a_pause_before_each_resend():
    eng = make([None], send_retries=2, send_delay_s=7)
    await run(eng)
    assert eng.pauses.count(7) >= 2


async def test_the_live_feed_keeps_one_record_per_part_not_one_per_try():
    eng = make([None, None, "delivered", "delivered", "delivered"], send_retries=2)
    await run(eng)
    rows = eng.store.delivery_states(eng.radio.ids)
    assert len(rows) == 3 and sorted(r["part"] for r in rows.values()) == [0, 1, 2]  # the first two tries of part 1 were folded into the third
    assert set(rows) == {eng.radio.ids[2], eng.radio.ids[3], eng.radio.ids[4]}


def test_the_retry_settings_have_limits():
    assert Settings().send_retries == 2 and Settings().retry_hop_step == 1
    for bad in ({"send_retries": 6}, {"send_retries": -1}, {"retry_hop_step": 4}):
        with pytest.raises(ValueError):
            Settings(**bad)


async def test_only_the_final_try_of_each_part_is_reported_back_to_be_tied_to_the_answer():
    eng = make([None, "delivered", "delivered", "delivered"], send_retries=2)
    s = eng._settings()
    ids = await eng._send(Packet(A, "N", "q", True), ["(1/3) one", "(2/3) two", "(3/3) three"], s)
    assert ids == [eng.radio.ids[1], eng.radio.ids[2], eng.radio.ids[3]]  # part 1's first try (id 101) is not among them

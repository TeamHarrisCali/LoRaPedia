"""The spam guard: a message that arrives before its sender's timer ran out is a strike; "Slow down" first, then a timeout with one notice and silence."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from lorapedia.api import create_app
from lorapedia.config import Settings
from lorapedia.embed import HashEmbedder
from lorapedia.engine import LIFT_NOTICE, SPAM_WARNING, TIMEOUT_NOTICE, Engine
from lorapedia.llm.base import MockLLM
from lorapedia.radio.base import Packet
from lorapedia.radio.simulator import SimulatorRadio
from lorapedia.retrieval.base import DemoRetriever
from lorapedia.store import Store

A, B = "!aaaa0001", "!bbbb0002"


def make(**settings):
    s = Settings(send_delay_s=0, **settings)
    t = [1000.0]

    async def nap(_):
        return None

    eng = Engine(settings=lambda: s, radio=SimulatorRadio(), llm=MockLLM(), retriever=DemoRetriever(), store=Store(), clock=lambda: t[0], sleep=nap)
    eng.t = t
    return eng


def pkt(text, sender=A):
    return Packet(sender, "N", text, True)


async def send(eng, text="what is a quasar?", sender=A):
    outcome = await eng.submit(pkt(text, sender))
    replies = []
    while not eng.queue.empty():
        job = eng.queue.get_nowait()
        before = len(eng.radio.sent)
        await eng.process(job)
        replies += [m.text for m in eng.radio.sent[before:]]
    return outcome, replies


async def flood(eng, n, sender=A):
    return [await send(eng, f"hi {i}", sender) for i in range(n)]


# ---- the ladder -----------------------------------------------------------------------------------------------------------------------------


async def test_the_first_message_inside_the_timer_gets_one_slow_down_and_is_still_queued():
    eng = make()
    assert (await send(eng))[0] == "queued"                       # the first one starts the timer
    outcome, replies = await send(eng, "and another")             # inside the 60 s timer: a strike
    assert outcome == "delayed" and replies == [SPAM_WARNING]     # "Slow down" instead of the "Queued" note
    outcome, replies = await send(eng, "and a third")
    assert outcome == "delayed" and SPAM_WARNING not in replies   # told once per burst; more airtime would just be more flooding


async def test_enough_strikes_put_the_sender_on_a_timeout_with_one_notice_and_then_silence():
    eng = make()
    results = await flood(eng, 8)
    outcomes = [o for o, _ in results]
    assert outcomes[:5] == ["queued", "delayed", "delayed", "delayed", "rate_limited"] and outcomes[5] == "timeout"   # 5 strikes (messages 2 to 6); the fifth hit the waiting cap
    assert results[5][1] == [TIMEOUT_NOTICE] and "timeout" in TIMEOUT_NOTICE.lower()
    assert [o for o, _ in results[6:]] == ["timeout", "timeout"] and all(r == [] for _, r in results[6:])        # no reply at all
    assert [t["id"] for t in eng.timeouts()] == [A] and 590 <= eng.timeouts()[0]["seconds_left"] <= 600


async def test_commands_do_not_work_during_a_timeout_either():
    eng = make()
    await flood(eng, 7)
    for cmd in ("?help", "?ping", "?stats", "?about", "?reset"):
        assert await send(eng, cmd) == ("timeout", [])


async def test_what_was_waiting_for_its_turn_is_dropped_when_the_timeout_starts():
    eng = make()
    results = await flood(eng, 6)
    assert eng.pending_count >= 0
    await send(eng, "?ping", B)                                    # other people are unaffected and the worker still runs
    await eng.queue.join() if False else None
    for task in list(eng._delayed):
        await task                                                 # the waiting questions come out of their cooldown...
    answered = []
    while not eng.queue.empty():
        job = eng.queue.get_nowait()
        before = len(eng.radio.sent)
        await eng.process(job)
        answered += [m.text for m in eng.radio.sent[before:] if m.to == A]
    assert answered == []                                          # ...and are dropped, not answered


async def test_the_timeout_ends_by_itself_and_the_sender_starts_clean():
    eng = make()
    await flood(eng, 7)
    eng.t[0] += 10 * 60 - 1
    assert (await send(eng, "?ping"))[0] == "timeout"
    eng.t[0] += 2
    assert (await send(eng, "?ping"))[0] == "command" and eng.timeouts() == []
    eng.t[0] += 120                                                # the timer of the earlier burst is long over
    assert (await send(eng))[0] == "queued"


async def test_strikes_older_than_the_window_do_not_add_up():
    eng = make()
    for i in range(12):
        assert (await send(eng, f"q{i}"))[0] != "timeout"
        eng.t[0] += 61                                             # one message every 61 s never beats the 60 s timer
    assert eng.timeouts() == [] and eng.strike_counts(60) == {}


async def test_one_noisy_sender_does_not_affect_anyone_else():
    eng = make()
    await flood(eng, 8, A)
    assert (await send(eng, "what is a quasar?", B))[0] == "queued"
    assert (await send(eng, "?ping", B))[0] == "command"


# ---- the settings ---------------------------------------------------------------------------------------------------------------------------


async def test_with_the_guard_off_flooding_is_queued_as_before():
    eng = make(spam_guard=False)
    results = await flood(eng, 8)
    assert all(o in ("queued", "delayed", "rate_limited") for o, _ in results) and eng.timeouts() == []
    assert all(SPAM_WARNING not in r and TIMEOUT_NOTICE not in r for _, r in results)


async def test_the_warning_can_be_switched_off_without_losing_the_timeout():
    eng = make(spam_warn=False)
    results = await flood(eng, 7)
    assert all(SPAM_WARNING not in r for _, r in results) and results[5][0] == "timeout" and results[5][1] == [TIMEOUT_NOTICE]


@pytest.mark.parametrize("strikes,expected_timeout_at", [(2, 2), (3, 3), (10, 10)])
async def test_the_number_of_strikes_is_a_setting(strikes, expected_timeout_at):
    eng = make(spam_strikes=strikes)
    outcomes = [o for o, _ in await flood(eng, strikes + 2)]
    assert outcomes.index("timeout") == expected_timeout_at


async def test_the_length_of_the_timeout_is_a_setting():
    eng = make(spam_timeout_min=3)
    await flood(eng, 7)
    assert 170 <= eng.timeouts()[0]["seconds_left"] <= 180


async def test_without_queueing_a_message_inside_the_timer_is_a_strike_too():
    eng = make(queue_when_limited=False)
    outcomes = [o for o, _ in await flood(eng, 8)]
    assert outcomes[0] == "queued" and "timeout" in outcomes and outcomes.index("timeout") == 5


async def test_a_sender_with_the_full_waiting_cap_also_earns_strikes():
    eng = make(max_queued_per_node=1, spam_strikes=3)
    outcomes = [o for o, _ in await flood(eng, 7)]
    assert "timeout" in outcomes


async def test_a_flood_of_commands_is_dropped_and_then_the_sender_is_on_a_timeout():
    eng = make()
    first = [await send(eng, "?ping") for _ in range(5)]
    assert all(o == "command" and r for o, r in first)             # five commands in a minute are fine
    flooded = [await send(eng, "?ping") for _ in range(7)]
    assert flooded[0][1] != [] and flooded[0][0] == "flood"        # the next is a strike; it gets the "Slow down" and nothing else
    assert flooded[-1] == ("timeout", []) and [t["id"] for t in eng.timeouts()] == [A]


def test_the_settings_have_sane_limits():
    s = Settings()
    assert (s.spam_guard, s.spam_strikes, s.spam_window_s, s.spam_timeout_min, s.spam_warn) == (True, 5, 60, 10, True)
    for bad in ({"spam_strikes": 1}, {"spam_window_s": 5}, {"spam_timeout_min": 0}, {"spam_strikes": 51}):
        with pytest.raises(ValueError):
            Settings(**bad)


# ---- clearing and listing -------------------------------------------------------------------------------------------------------------------


async def test_an_operator_can_lift_a_timeout_at_once():
    eng = make()
    await flood(eng, 7)
    assert eng.clear_timeout(A) is True and eng.clear_timeout(A) is False
    assert (await send(eng, "?ping"))[0] == "command"


def test_the_api_lists_timeouts_and_clears_them(tmp_path):
    app = create_app(str(tmp_path), llm=MockLLM(), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    with TestClient(app) as c:
        eng = app.state.engine
        eng._timeouts[A] = eng._clock() + 300
        eng._strikes[B] = __import__("collections").deque([eng._clock()])
        assert c.get("/api/limits/timeouts").json()["timeouts"][0]["id"] == A
        rows = {r["id"]: r for r in c.get("/api/limits").json()["nodes"]}
        assert 295 <= rows[A]["timeout_left"] <= 300 and rows[A]["strikes"] == 0 and rows[B]["strikes"] == 1 and rows[B]["timeout_left"] is None
        assert c.delete(f"/api/limits/timeouts/{A}").json() == {"cleared": A}
        assert c.delete(f"/api/limits/timeouts/{A}").status_code == 404 and c.get("/api/limits/timeouts").json()["timeouts"] == []


# ---- the details that need a real wait --------------------------------------------------------------------------------------------------------


def make_gated(**settings):
    """An engine whose cooldown waits really wait, until the test opens the gate."""
    import asyncio

    s = Settings(send_delay_s=0, **settings)
    t = [1000.0]
    gate = asyncio.Event()

    async def nap(_):
        await gate.wait()

    eng = Engine(settings=lambda: s, radio=SimulatorRadio(), llm=MockLLM(), retriever=DemoRetriever(), store=Store(), clock=lambda: t[0], sleep=nap)
    eng.t, eng.gate = t, gate
    return eng


async def drain(eng):
    out = []
    while not eng.queue.empty():
        job = eng.queue.get_nowait()
        before = len(eng.radio.sent)
        await eng.process(job)
        out += [m.text for m in eng.radio.sent[before:]]
    return out


async def test_questions_waiting_out_their_cooldown_are_dropped_when_the_sender_goes_on_timeout():
    import asyncio

    eng = make_gated()
    for i in range(6):
        await eng.submit(pkt(f"what is a quasar {i}?"))
    assert [t["id"] for t in eng.timeouts()] == [A]
    eng.gate.set()                                       # the cooldowns end now...
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    texts = await drain(eng)
    assert TIMEOUT_NOTICE in texts and not any("quasar" in t.lower() for t in texts)      # ...and nothing waiting is answered


async def test_a_question_already_in_the_queue_is_dropped_when_the_sender_goes_on_timeout():
    eng = make()
    for i in range(6):
        await eng.submit(pkt(f"what is a quasar {i}?"))          # the first one is in the queue, not yet answered
    texts = await drain(eng)
    assert not any("quasar" in t.lower() for t in texts) and TIMEOUT_NOTICE in texts


async def test_strikes_expire_after_the_strike_window_even_when_each_message_is_inside_the_timer():
    eng = make(rate_limit_window_s=120, spam_window_s=30)        # a 120 s timer, but only strikes from the last 30 s count
    outcomes = []
    for i in range(14):
        outcomes.append((await send(eng, f"q{i}"))[0])
        eng.t[0] += 35
    assert "timeout" not in outcomes and eng.timeouts() == []


async def test_after_a_short_timeout_the_sender_is_not_held_back_by_slots_reserved_before_it():
    eng = make(spam_timeout_min=1)
    await flood(eng, 7)
    eng.t[0] += 61
    assert (await send(eng, "what is a quasar?"))[0] == "queued"  # immediately, not "delayed" behind the old reservations


# ---- the sender is told when the timeout is over -----------------------------------------------------------------------------------------------


def make_timed(**settings):
    """An engine whose sleep moves its clock: the timer that announces the end of a timeout then fires as soon as the loop runs it."""
    s = Settings(send_delay_s=0, **settings)
    t = [1000.0]
    slept = []

    async def nap(d):
        slept.append(d)
        t[0] += d

    eng = Engine(settings=lambda: s, radio=SimulatorRadio(), llm=MockLLM(), retriever=DemoRetriever(), store=Store(), clock=lambda: t[0], sleep=nap)
    eng.t, eng.slept = t, slept
    return eng


async def drain_to(eng):
    out = []
    while not eng.queue.empty():
        before = len(eng.radio.sent)
        await eng.process(eng.queue.get_nowait())
        out += [(m.to, m.text) for m in eng.radio.sent[before:]]
    return out


async def settle():
    for _ in range(10):
        await asyncio.sleep(0)


async def test_a_quiet_sender_is_told_when_the_timeout_is_over_by_a_timer():
    eng = make_timed()
    await flood(eng, 7)                       # the timeout starts (its notice and the silence after it are checked elsewhere)
    eng.t[0] = 1000.0                          # the flood ran on the engine's clock without time passing
    await settle()                             # the timer sleeps for the timeout (plus a second), which moves the clock past its end
    assert eng.slept and eng.slept[-1] == 10 * 60 + 1
    sent = await drain_to(eng)
    assert sent == [(A, LIFT_NOTICE)] and eng.timeouts() == []
    assert (await send(eng, "?ping"))[0] == "command"   # and they may ask again


async def test_the_notice_is_sent_once_to_the_one_who_was_on_timeout():
    eng = make_timed()
    await flood(eng, 7)
    await flood(eng, 1, sender=B)
    await settle()
    sent = await drain_to(eng)
    assert [t for t in sent if t[1] == LIFT_NOTICE] == [(A, LIFT_NOTICE)]
    eng._lift_expired()
    assert await drain_to(eng) == []              # nothing more, however often it is looked at


async def test_the_notice_can_be_switched_off():
    eng = make_timed(spam_lift_notice=False)
    await flood(eng, 7)
    await settle()
    assert all(text != LIFT_NOTICE for _, text in await drain_to(eng)) and eng.timeouts() == []


async def test_an_operator_lifting_the_timeout_tells_the_sender_too():
    eng = make()
    await flood(eng, 7)
    assert eng.clear_timeout(A) is True
    assert await drain_to(eng) == [(A, LIFT_NOTICE)]
    assert eng.clear_timeout(A) is False and await drain_to(eng) == []   # not on a timeout any more: nothing to announce


async def test_a_sender_who_is_not_on_timeout_is_never_told_one_is_over():
    eng = make()
    assert eng.clear_timeout(A) is False and eng.queue.empty()


async def test_everything_is_dropped_until_the_timeout_is_over_then_the_notice_comes_first():
    eng = make()
    await flood(eng, 7)
    for text in ("what is a quasar?", "?ping", "?help", "how many nodes are around?"):
        assert await send(eng, text) == ("timeout", [])      # questions, commands and mesh questions: all dropped, none answered
    eng.t[0] += 10 * 60 + 1
    outcome, replies = await send(eng, "?ping")
    assert outcome == "command" and replies[0] == LIFT_NOTICE and len(replies) == 2


async def test_a_second_timeout_is_not_cut_short_by_the_first_ones_timer():
    eng = make()
    await flood(eng, 7)
    eng.clear_timeout(A)
    await drain_to(eng)
    eng.t[0] += 120
    await flood(eng, 7)                         # a fresh burst, a fresh timeout
    eng.t[0] += 480                             # the first timer's moment (600 s after the start) has passed, the second timeout has not
    eng._lift_expired()
    assert [t["id"] for t in eng.timeouts()] == [A]

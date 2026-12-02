"""The banner's data: how many replies were lost to two radios being too close, and what the radio's transmit power is."""
import time

from fastapi.testclient import TestClient

from lorapedia.api import CLOSE_RANGE_DBM, create_app
from lorapedia.embed import HashEmbedder
from lorapedia.store import Store

NOTE = "no acknowledgement after the retries; its signal here was -9 dBm, so strong that the radios may be overloading each other: move them a few metres apart"


def test_only_recent_failures_with_the_close_range_note_are_counted():
    s = Store()
    now = time.time()
    s.delivery_sent(1, "!a1b2c3d4", ts=now - 60)
    s.delivery_update(1, "failed", NOTE, ts=now - 30)
    s.delivery_sent(2, "!a1b2c3d4", ts=now - 60)
    s.delivery_update(2, "failed", "no acknowledgement after the retries", ts=now - 30)  # failed, but not put down to closeness
    s.delivery_sent(3, "!a1b2c3d4", ts=now - 60)
    s.delivery_update(3, "delivered", None, ts=now - 30)
    s.delivery_sent(4, "!a1b2c3d4", ts=now - 3 * 86400)
    s.delivery_update(4, "failed", NOTE, ts=now - 3 * 86400)  # too old
    assert s.close_range_failures(now - 86400) == 1
    assert s.close_range_failures(now - 4 * 86400) == 2


def test_the_endpoint_reports_the_count_and_the_suggested_power(tmp_path):
    app = create_app(str(tmp_path), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    with TestClient(app, base_url="http://localhost") as c:
        assert c.get("/api/radio/close-range").json() == {"failures": 0, "tx_power": None, "rx_boosted_gain": None, "suggested_tx_power": CLOSE_RANGE_DBM,
                                                          "connected": False, "writable": False}
        store = app.state.engine.store
        store.delivery_sent(9, "!a1b2c3d4")
        store.delivery_update(9, "failed", NOTE)
        r = c.get("/api/radio/close-range").json()
        assert r["failures"] == 1 and r["suggested_tx_power"] == 10

"""A failed delivery to a node heard at an overloading signal says so where the failure is shown."""
from fastapi.testclient import TestClient

from lorapedia.api import create_app
from lorapedia.embed import HashEmbedder
from lorapedia.mesh.observe import Observation

NODE = "!3f6f292c"


def app_with(tmp_path, rssi):
    app = create_app(str(tmp_path), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    return app


def heard(app, rssi):
    app.state.mesh.record(Observation(node_id=NODE, num=0x3F6F292C, ts=1_800_000_000.0, hops=0, rssi=rssi, snr=6.0, portnum="TEXT_MESSAGE_APP"))


async def test_a_failure_at_an_extreme_signal_names_the_likely_cause(tmp_path):
    app = app_with(tmp_path, -9)
    with TestClient(app, base_url="http://localhost"):
        store = app.state.engine.store
        heard(app, -9)
        store.delivery_sent(77, NODE, part=0)
        await app.state.mesh.flush()
        app.state.radio._on_delivery(77, "failed", "no acknowledgement after the retries")
        detail = store.delivery_states([77])[77]["detail"]
        assert detail.startswith("no acknowledgement after the retries; its signal here was -9 dBm") and "a few metres apart" in detail


async def test_a_failure_at_a_normal_signal_is_left_as_it_was(tmp_path):
    app = app_with(tmp_path, -90)
    with TestClient(app, base_url="http://localhost"):
        store = app.state.engine.store
        heard(app, -90)
        store.delivery_sent(78, NODE, part=0)
        await app.state.mesh.flush()
        app.state.radio._on_delivery(78, "failed", "no acknowledgement after the retries")
        assert store.delivery_states([78])[78]["detail"] == "no acknowledgement after the retries"


async def test_a_delivery_that_worked_never_gets_the_note(tmp_path):
    app = app_with(tmp_path, -9)
    with TestClient(app, base_url="http://localhost"):
        store = app.state.engine.store
        heard(app, -9)
        store.delivery_sent(79, NODE, part=0)
        await app.state.mesh.flush()
        app.state.radio._on_delivery(79, "delivered", None)
        assert store.delivery_states([79])[79]["detail"] is None


async def test_a_node_with_no_signal_on_record_is_left_alone(tmp_path):
    app = app_with(tmp_path, None)
    with TestClient(app, base_url="http://localhost"):
        store = app.state.engine.store
        store.delivery_sent(80, "!aaaa0001", part=0)
        app.state.radio._on_delivery(80, "failed", "no acknowledgement after the retries")
        assert store.delivery_states([80])[80]["detail"] == "no acknowledgement after the retries"

"""Web UI protection: security headers, Host and Origin checks, and the optional password."""
import pytest
from fastapi.testclient import TestClient

from lorapedia import webguard
from lorapedia.api import create_app
from lorapedia.embed import HashEmbedder
from lorapedia.llm.base import MockLLM
from lorapedia.webguard import Auth, host_ok, is_loopback, origin_ok


def make_client(tmp_path, **kw):
    app = create_app(str(tmp_path), llm=MockLLM(), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60})
    return app, TestClient(app, base_url=kw.get("base_url", "http://localhost"))


@pytest.fixture
def client(tmp_path):
    app, c = make_client(tmp_path)
    with c:
        yield c


# ---- pure checks -----------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000", "192.168.1.20:8000", "lorapedia", "mynode.local:8000", "pi.lan", "10.0.0.5"])
def test_ordinary_hosts_are_allowed(host):
    assert host_ok(host)


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "a.b.c.example.com", "", "attacker.com:80"])
def test_a_rebinding_name_is_refused(host):
    assert not host_ok(host)


def test_an_added_name_is_allowed_and_only_that_one():
    assert host_ok("node.example.org:8000", ["node.example.org"]) and not host_ok("other.example.org", ["node.example.org"])


def test_loopback_detection():
    assert is_loopback("localhost:8000") and is_loopback("127.0.0.1") and is_loopback("[::1]:8000")
    assert not is_loopback("192.168.1.2:8000") and not is_loopback("lorapedia:8000") and not is_loopback("")


def test_origin_must_match_the_host():
    assert origin_ok("http://localhost:8000", "localhost:8000")
    assert not origin_ok("http://evil.example", "localhost:8000") and not origin_ok("null", "localhost:8000") and not origin_ok("", "localhost:8000")
    assert not origin_ok("http://localhost:9999", "localhost:8000")  # another port is another site


# ---- headers ---------------------------------------------------------------------------------------------------------------------------------


def test_every_response_carries_the_security_headers(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src 'self'" in csp and "unsafe-eval" not in csp
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY" and r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"


def test_a_refusal_carries_the_headers_too(client):
    r = client.get("/api/health", headers={"Host": "evil.example"})
    assert r.status_code == 421 and "content-security-policy" in r.headers


# ---- host and origin -------------------------------------------------------------------------------------------------------------------------


def test_a_rebound_host_name_gets_nothing(client):
    r = client.get("/api/settings", headers={"Host": "evil.example"})
    assert r.status_code == 421 and "allowed_hosts" not in r.text


def test_an_added_host_name_works(client):
    client.put("/api/settings", json={**client.get("/api/settings").json(), "allowed_hosts": ["node.example.org"]})
    assert client.get("/api/health", headers={"Host": "node.example.org"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "other.example.org"}).status_code == 421


def test_a_post_from_another_site_is_refused_and_changes_nothing(client):
    before = client.get("/api/settings").json()
    r = client.put("/api/settings", json={**before, "byte_limit": 100}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert client.get("/api/settings").json() == before


@pytest.mark.parametrize("method,path", [("POST", "/api/queries/../memory/clear"), ("POST", "/api/memory/clear"), ("DELETE", "/api/queries"), ("POST", "/api/kb/sample"),
                                          ("POST", "/api/radio/test-send"), ("DELETE", "/api/limits/timeouts/!a1b2c3d4"), ("PUT", "/api/auth/password")])
def test_state_changing_routes_all_refuse_a_cross_site_request(client, method, path):
    r = client.request(method, path, json={}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_a_browser_that_says_cross_site_without_an_origin_is_refused(client):
    assert client.post("/api/memory/clear", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/memory/clear", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_the_own_page_and_plain_scripts_still_work(client):
    assert client.post("/api/memory/clear", headers={"Origin": "http://localhost"}).status_code == 200  # the UI
    assert client.post("/api/memory/clear").status_code == 200  # curl sends no Origin


def test_reading_needs_no_origin_check_but_a_foreign_socket_is_closed(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"Host": "localhost", "Origin": "http://evil.example"}):
            pass
    with client.websocket_connect("/ws", headers={"Host": "localhost", "Origin": "http://localhost"}):  # the test client's default Host is "testserver"
        pass


# ---- the password ----------------------------------------------------------------------------------------------------------------------------


def test_without_a_password_everything_is_open_and_the_status_says_so(client):
    s = client.get("/api/auth/status").json()
    assert s == {"required": False, "authenticated": True, "exposed": False}
    assert client.get("/api/settings").status_code == 200


def test_the_status_warns_when_the_page_is_opened_from_elsewhere(client):
    assert client.get("/api/auth/status", headers={"Host": "192.168.1.20:8000"}).json()["exposed"] is True


def test_setting_a_password_locks_the_api_but_not_health_or_login(client):
    assert client.put("/api/auth/password", json={"new": "correct horse"}).json() == {"required": True}
    assert client.get("/api/settings").status_code == 200  # the setter stays logged in
    fresh = TestClient(client.app, base_url="http://localhost")
    assert fresh.get("/api/settings").status_code == 401
    assert fresh.get("/api/queries").status_code == 401
    assert fresh.get("/api/health").status_code == 200
    s = fresh.get("/api/auth/status").json()
    assert s["required"] is True and s["authenticated"] is False


def test_the_live_feed_needs_the_login(client):
    from starlette.websockets import WebSocketDisconnect
    client.put("/api/auth/password", json={"new": "correct horse"})
    fresh = TestClient(client.app, base_url="http://localhost")
    with pytest.raises(WebSocketDisconnect):
        with fresh.websocket_connect("/ws"):
            pass
    with client.websocket_connect("/ws", headers={"Cookie": f"lp_session={client.cookies['lp_session']}"}):  # the test client does not send its cookies on a socket
        pass


def test_login_with_the_right_and_the_wrong_password(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    fresh = TestClient(client.app, base_url="http://localhost")
    assert fresh.post("/api/auth/login", json={"password": "nope nope"}).status_code == 401
    assert fresh.get("/api/settings").status_code == 401
    r = fresh.post("/api/auth/login", json={"password": "correct horse"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert fresh.get("/api/settings").status_code == 200


def test_the_password_is_stored_only_as_a_salted_hash(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    saved = client.app.state.auth.store.get_json("web_auth")
    assert set(saved) == {"salt", "hash"} and "correct" not in str(saved)
    assert client.get("/api/settings").text.count("correct horse") == 0
    other = webguard.hash_password("correct horse")
    assert other["hash"] != saved["hash"]  # a new salt each time


def test_five_wrong_guesses_lock_the_door_for_a_while(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    fresh = TestClient(client.app, base_url="http://localhost")
    for _ in range(5):
        assert fresh.post("/api/auth/login", json={"password": "wrong wrong"}).status_code == 401
    r = fresh.post("/api/auth/login", json={"password": "correct horse"})  # even the right one is refused now
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_the_lockout_ends_with_time(tmp_path):
    now = [1000.0]
    app, c = make_client(tmp_path)
    app.state.auth.clock = lambda: now[0]
    with c:
        c.put("/api/auth/password", json={"new": "correct horse"})
        fresh = TestClient(app, base_url="http://localhost")
        for _ in range(5):
            fresh.post("/api/auth/login", json={"password": "wrong wrong"})
        assert fresh.post("/api/auth/login", json={"password": "correct horse"}).status_code == 429
        now[0] += webguard.FAILURE_WINDOW + 1
        assert fresh.post("/api/auth/login", json={"password": "correct horse"}).status_code == 200


def test_changing_the_password_needs_the_current_one_and_ends_other_sessions(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    other = TestClient(client.app, base_url="http://localhost")
    other.post("/api/auth/login", json={"password": "correct horse"})
    assert other.get("/api/settings").status_code == 200
    assert client.put("/api/auth/password", json={"current": "guess guess", "new": "battery staple"}).status_code == 403
    assert client.put("/api/auth/password", json={"current": "correct horse", "new": "battery staple"}).status_code == 200
    assert other.get("/api/settings").status_code == 401  # logged out by the change
    assert client.get("/api/settings").status_code == 200  # the changer stays in
    assert TestClient(client.app, base_url="http://localhost").post("/api/auth/login", json={"password": "correct horse"}).status_code == 401


def test_removing_the_password_opens_the_node_again(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    assert client.put("/api/auth/password", json={"current": "correct horse", "new": ""}).json() == {"required": False}
    assert TestClient(client.app, base_url="http://localhost").get("/api/settings").status_code == 200


def test_a_too_short_password_is_refused(client):
    assert client.put("/api/auth/password", json={"new": "short"}).status_code == 400
    assert client.get("/api/auth/status").json()["required"] is False


def test_logout_ends_the_session(client):
    client.put("/api/auth/password", json={"new": "correct horse"})
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/settings").status_code == 401


def test_the_password_survives_a_restart(tmp_path):
    app, c = make_client(tmp_path)
    with c:
        c.put("/api/auth/password", json={"new": "correct horse"})
    app2, c2 = make_client(tmp_path)
    with c2:
        assert c2.get("/api/settings").status_code == 401  # sessions are in memory: a restart logs everyone out
        assert c2.post("/api/auth/login", json={"password": "correct horse"}).status_code == 200


def test_an_expired_session_is_refused():
    class KV:
        def __init__(self): self.d = {}
        def get_json(self, k, default=None): return self.d.get(k, default)
        def set_json(self, k, v): self.d[k] = v
    now = [0.0]
    a = Auth(KV(), clock=lambda: now[0])
    a.set_password("correct horse")
    t = a.start_session()
    assert a.valid(t)
    now[0] += webguard.SESSION_SECONDS + 1
    assert not a.valid(t) and not a.valid(None) and not a.valid("made-up")


def test_the_page_itself_stays_public_but_holds_no_data(tmp_path):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<html>hi</html>")
    import os
    os.environ["LORAPEDIA_STATIC"] = str(ui)
    try:
        app, c = make_client(tmp_path / "d")
    finally:
        del os.environ["LORAPEDIA_STATIC"]
    with c:
        c.put("/api/auth/password", json={"new": "correct horse"})
        fresh = TestClient(app, base_url="http://localhost")
        r = fresh.get("/")
        assert r.status_code == 200 and "hi" in r.text and "content-security-policy" in r.headers

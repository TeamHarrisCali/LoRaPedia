"""Protection for the web UI and its API: security headers, a Host check, a same-origin check, and an optional password.

* Headers: a Content-Security-Policy that allows only this page's own files, no framing, no sniffing, no referrer.
* Host check: a browser on another site can be tricked into talking to this node by DNS rebinding (a name that suddenly points at 127.0.0.1). Such a
  request carries a Host that is not ours, so it is refused. Allowed: IP addresses, single-word names (localhost, a machine name), .local/.lan names,
  and any name the operator adds in Settings.
* Same-origin check: a page on another site can send a POST or open the live-feed socket from the visitor's browser. Browsers say where such a
  request came from (Origin, Sec-Fetch-Site), so one that did not come from this page is refused. Programs like curl send neither and are not affected.
* Password (optional, off by default): when set, every API call and the live feed need a session cookie from POST /api/auth/login. The password is
  stored only as a salted scrypt hash. Failed logins are rate-limited. The page itself (the HTML, CSS and JS) holds no data and stays public.

None of this encrypts the connection: over plain http on a shared network a password can be read. The README says to use it behind https or a VPN.
"""
import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from collections import deque
from typing import Callable
from urllib.parse import urlsplit

SESSION_COOKIE = "lp_session"
SESSION_SECONDS = 7 * 24 * 3600
MAX_FAILURES = 5  # wrong passwords per address (and 4x that overall) inside FAILURE_WINDOW
FAILURE_WINDOW = 300.0
MIN_PASSWORD = 8
MAX_PASSWORD = 200
PUBLIC_API = ("/api/health", "/api/auth/status", "/api/auth/login")  # the Docker health check and the login page itself
LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".localhost")
UNSAFE_METHODS = {"POST", "PUT", "DELETE", "PATCH"}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
       "connect-src 'self' ws: wss:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
SECURITY_HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]


def hostname(host: str) -> str:
    """The name part of a Host header: no port, no brackets."""
    h = host.strip().lower()
    if h.startswith("["):
        end = h.find("]")
        return h[1:end] if end > 0 else ""
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def is_loopback(host: str) -> bool:
    name = hostname(host)
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def host_ok(host: str, extra: list[str] | tuple[str, ...] = ()) -> bool:
    name = hostname(host)
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True  # a rebinding attack needs a name of its own: it can never arrive as an address
    except ValueError:
        pass
    if "." not in name or name.endswith(LOCAL_SUFFIXES):
        return True
    return name in {e.strip().lower() for e in extra}


def origin_ok(origin: str, host: str, extra: list[str] | tuple[str, ...] = ()) -> bool:
    if not origin or origin == "null":
        return False
    parts = urlsplit(origin)
    if parts.netloc.lower() == host.strip().lower():
        return True
    return bool(parts.hostname) and parts.hostname.lower() in {e.strip().lower() for e in extra}


def hash_password(password: str, salt: bytes | None = None) -> dict:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return {"salt": salt.hex(), "hash": digest.hex()}


class Auth:
    """The optional password, the sessions it hands out, and the limit on wrong guesses. The hash is kept in the store's kv table."""

    KEY = "web_auth"

    def __init__(self, store, clock: Callable[[], float] = time.monotonic):
        self.store = store
        self.clock = clock
        self.sessions: dict[str, float] = {}
        self.failures: dict[str, deque] = {}
        self.all_failures: deque = deque()

    @property
    def required(self) -> bool:
        return bool(self.store.get_json(self.KEY))

    def verify(self, password: str) -> bool:
        saved = self.store.get_json(self.KEY)
        if not saved or not isinstance(password, str) or len(password) > MAX_PASSWORD:
            return False
        want = hash_password(password, bytes.fromhex(saved["salt"]))["hash"]
        return hmac.compare_digest(want, saved["hash"])

    def set_password(self, password: str) -> None:
        """Set, change or (with an empty string) remove the password. Every session ends; the caller then starts a new one."""
        if password == "":
            self.store.set_json(self.KEY, None)
        else:
            self.store.set_json(self.KEY, hash_password(password))
        self.sessions.clear()

    # sessions
    def start_session(self) -> str:
        now = self.clock()
        self.sessions = {t: exp for t, exp in self.sessions.items() if exp > now}
        token = secrets.token_urlsafe(32)
        self.sessions[token] = now + SESSION_SECONDS
        return token

    def valid(self, token: str | None) -> bool:
        if not self.required:
            return True
        exp = self.sessions.get(token or "")
        if exp is None or exp <= self.clock():
            self.sessions.pop(token or "", None)
            return False
        return True

    def end_session(self, token: str | None) -> None:
        self.sessions.pop(token or "", None)

    # wrong guesses
    def wait(self, who: str) -> int:
        """Seconds until `who` may try again (0 when allowed now)."""
        now = self.clock()
        for q in (self.failures.setdefault(who, deque()), self.all_failures):
            while q and q[0] <= now - FAILURE_WINDOW:
                q.popleft()
        mine = self.failures[who]
        if not mine:
            self.failures.pop(who, None)
        wait = 0.0
        if len(mine) >= MAX_FAILURES:
            wait = mine[0] + FAILURE_WINDOW - now
        if len(self.all_failures) >= MAX_FAILURES * 4:
            wait = max(wait, self.all_failures[0] + FAILURE_WINDOW - now)
        return int(wait) + 1 if wait > 0 else 0

    def note_failure(self, who: str) -> None:
        now = self.clock()
        self.failures.setdefault(who, deque()).append(now)
        self.all_failures.append(now)
        if len(self.failures) > 1000:  # a flood of addresses must not grow this forever
            self.failures.pop(next(iter(self.failures)))

    def note_success(self, who: str) -> None:
        self.failures.pop(who, None)


def cookie_header(token: str, secure: bool) -> str:
    return f"{SESSION_COOKIE}={token}; Max-Age={SESSION_SECONDS}; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if secure else "")


def clear_cookie_header(secure: bool) -> str:
    return f"{SESSION_COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if secure else "")


def read_cookie(header: str, name: str = SESSION_COOKIE) -> str | None:
    for piece in header.split(";"):
        key, _, value = piece.strip().partition("=")
        if key == name:
            return value
    return None


class WebGuard:
    """Pure ASGI middleware (so it covers the WebSocket too)."""

    def __init__(self, app, auth: Auth, extra_hosts: Callable[[], list[str]] = lambda: []):
        self.app, self.auth, self.extra_hosts = app, auth, extra_hosts

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        host, extra = headers.get("host", ""), self.extra_hosts()
        is_ws = scope["type"] == "websocket"
        path = scope["path"]

        problem = None
        if not host_ok(host, extra):
            problem = (421, "This name is not allowed to reach LoRaPedia. Open it by its address, or add the name in Settings, Security.")
        elif is_ws or scope["method"] in UNSAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None:
                if not origin_ok(origin, host, extra):
                    problem = (403, "This request came from another site and was refused.")
            elif headers.get("sec-fetch-site") == "cross-site":
                problem = (403, "This request came from another site and was refused.")
        if problem is None and (is_ws or path.startswith("/api/")) and path not in PUBLIC_API:
            if not self.auth.valid(read_cookie(headers.get("cookie", ""))):
                problem = (401, "Log in first.")

        if problem is not None:
            if is_ws:
                await send({"type": "websocket.close", "code": 1008})
                return
            body = json.dumps({"detail": problem[1]}).encode()
            await send({"type": "http.response.start", "status": problem[0],
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *SECURITY_HEADERS]})
            await send({"type": "http.response.body", "body": body})
            return
        if is_ws:
            return await self.app(scope, receive, send)

        async def with_headers(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message["headers"]}
                add = [(k, v) for k, v in SECURITY_HEADERS if k not in have]
                if path.startswith("/api/") and b"cache-control" not in have:
                    add.append((b"cache-control", b"no-store"))
                message = {**message, "headers": [*message["headers"], *add]}
            await send(message)

        await self.app(scope, receive, with_headers)

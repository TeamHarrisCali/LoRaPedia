"""Make the app's own log lines visible. Python shows only warnings unless told otherwise, so the node's decisions (a sender put on a timeout, a part sent again,
an acknowledgement that never came) were invisible in `docker compose logs`. These lines name the node and what happened, never what anyone asked or answered."""
import logging
import os

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging() -> None:
    """Send `lorapedia.*` log lines at INFO (or $LORAPEDIA_LOG_LEVEL) to stderr. Safe to call more than once."""
    log = logging.getLogger("lorapedia")
    level = getattr(logging, os.environ.get("LORAPEDIA_LOG_LEVEL", "INFO").upper(), logging.INFO)
    log.setLevel(level)
    if not any(getattr(h, "_lorapedia", False) for h in log.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_FORMAT, "%Y-%m-%d %H:%M:%S"))
        handler._lorapedia = True  # type: ignore[attr-defined]
        log.addHandler(handler)

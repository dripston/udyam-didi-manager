"""One shared, kept-alive HTTP connection pool to api.sarvam.ai.

Opening a fresh TLS connection for every call is slow on a small cloud instance (DNS + handshake on a
tenth of a CPU), and a setup turn makes several calls. Reusing connections removes that cost.
Each call's time is logged so slowness can be traced to Sarvam or to us."""
import logging
import time

import httpx

log = logging.getLogger("didi.sarvam")
_client = httpx.Client(timeout=httpx.Timeout(60, connect=10),
                       limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=120))


def post(url: str, **kw) -> httpx.Response:
    t = time.perf_counter()
    try:
        return _client.post(url, **kw)
    finally:
        log.info("sarvam %s %.2fs", url.rsplit("/", 1)[-1], time.perf_counter() - t)

"""A small per-IP limit on the endpoints that spend Sarvam credits, for a public demo.

In memory (resets on restart), sliding one-minute window. DIDI_AI_PER_MIN sets the limit (0 = off);
demo reset is always held to 3 a minute.
"""
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

from . import config

PER_MIN = int(config.env("DIDI_AI_PER_MIN", "30") or 0)
COSTLY = ("/sim/", "/command", "/voice", "/setup/turn", "/setup/talk", "/setup/opening", "/api/tts", "/api/translate", "/listing")
_hits: dict[tuple, deque] = defaultdict(deque)


def _bucket(request: Request):
    path = request.url.path
    if path.endswith("/api/demo/reset"):
        return "reset", 3
    if PER_MIN and any(k in path for k in COSTLY) and (request.method == "POST" or path.endswith("/setup/opening")):
        return "ai", PER_MIN
    return None, 0


async def limit_costly(request: Request, call_next):
    kind, cap = _bucket(request)
    if kind:
        fwd = request.headers.get("x-forwarded-for")
        ip = (fwd.split(",")[0] if fwd else (request.client.host if request.client else "?")).strip()
        q, now = _hits[(ip, kind)], time.monotonic()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= cap:
            return JSONResponse({"detail": "Too many requests. Please wait a minute."}, status_code=429)
        q.append(now)
    return await call_next(request)

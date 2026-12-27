"""Made-to-order: when customers order more than she has, Didi phones her with what to cook.

The call starts PRODUCTION_CALL_DELAY seconds (default 2, just enough for the order to be saved) after the latest such
order and then covers all of them in one call. Recording the batch (by voice or in the app) fills the
waiting orders first (inventory.fill_waiting).
"""
import logging
import threading
from datetime import timedelta

from .. import config
from ..db import now, row, tx

log = logging.getLogger("didi.production")
_timers: dict[str, threading.Timer] = {}
_lock = threading.Lock()


def schedule(seller_id: str) -> None:
    from . import sarvam_calls
    if config.env("DIDI_DISABLE_SCHEDULER") or not sarvam_calls.platform_enabled():
        return
    with _lock:
        old = _timers.pop(seller_id, None)
        if old:
            old.cancel()
        t = threading.Timer(config.PRODUCTION_CALL_DELAY, call_if_needed, args=(seller_id,))
        t.daemon = True
        _timers[seller_id] = t
        t.start()


def call_if_needed(seller_id: str) -> dict | None:
    from . import inventory, orders, sarvam_calls
    with _lock:
        _timers.pop(seller_id, None)
    with tx() as conn:
        need = inventory.to_make(conn, seller_id)
        if not need:
            return None
        recent = row(conn.execute(
            "SELECT id FROM calls WHERE seller_id=? AND kind='production' AND created_at>=?",
            (seller_id, (now() - timedelta(minutes=3)).isoformat(timespec="seconds"))))
        if recent:                                   # she was just called about it
            return None
        what = "; ".join(f"{n['qty']:g} {n['unit']} {n['product']}" for n in need)
        log.info("production call for %s: %s", seller_id, what)
        return sarvam_calls.place_call(conn, orders.seller(conn, seller_id), "production", f"To make: {what}",
                                       note=note(need))


def note(need: list[dict]) -> str:
    """What Didi says on the call, ready before it starts (no lookup while she waits)."""
    from .briefing import _d, amount
    parts = []
    for n in need:
        k = len(n["order_ids"].split(","))
        shop = ", ".join(f"{amount(x['qty'], x['unit'])} {x['material']}" for x in n["shopping"])
        parts.append(f"Make {amount(n['qty'], n['unit'])} of {n['product']} for {k} order{'s' if k > 1 else ''} "
                     f"({n['customers']}), promised by {_d(n['due'])}." + (f" To buy: {shop}." if shop else ""))
    return " ".join(parts)

"""Background jobs: morning calls, expiry checks and customer reminders."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from . import config
from .db import now, rows, tx
from .services import briefing, inventory, reminders, sarvam_calls

log = logging.getLogger("didi.scheduler")


def morning_calls() -> list[dict]:
    """Every minute: call each seller whose briefing time has come today (once a day)."""
    hhmm = now().strftime("%H:%M")
    placed = []
    with tx() as conn:
        for s in briefing.due_for_call(conn, hhmm):
            if hhmm > "12:00":          # missed the morning (server was off): do not call late
                continue
            placed.append(sarvam_calls.place_call(conn, s, "briefing", "morning briefing"))
    if placed:
        log.info("Morning calls: %s", placed)
    return placed


def daily_jobs() -> dict:
    with tx() as conn:
        expired = inventory.expire_batches(conn)
        sellers = rows(conn.execute("SELECT id FROM sellers WHERE phone NOT LIKE 'old:%'"))
        reorder = sum(reminders.reorder_reminders(conn, s["id"]) for s in sellers)
        payment = sum(reminders.payment_reminders(conn, s["id"]) for s in sellers)
    out = {"expired_batches": len(expired), "reorder_reminders": reorder, "payment_reminders": payment}
    log.info("Daily jobs: %s", out)
    return out


def start() -> BackgroundScheduler:
    sched = BackgroundScheduler(timezone=config.TZ)
    sched.add_job(morning_calls, "cron", minute="*", id="morning_calls", max_instances=1, coalesce=True)
    sched.add_job(daily_jobs, "cron", hour=10, minute=30, id="daily_jobs", coalesce=True)
    sched.add_job(midnight_expiry, "cron", hour=0, minute=5, id="midnight_expiry", coalesce=True)
    sched.start()
    return sched


def midnight_expiry() -> None:
    with tx() as conn:
        inventory.expire_batches(conn)

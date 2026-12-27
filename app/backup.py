"""Keeps the SQLite file safe across Render restarts.

Render's free disk is wiped on every deploy, so a copy of the whole database lives in Render Postgres
(DATABASE_URL). On boot the copy is restored; after any write a background thread saves a fresh copy
within a few seconds, and once more on shutdown. Without DATABASE_URL (local, tests) this does nothing.
"""
import logging
import sqlite3
import threading
import time

from . import config

log = logging.getLogger("didi.backup")
_dirty = threading.Event()
_stop = threading.Event()
_lock = threading.Lock()
_thread: threading.Thread | None = None


def enabled() -> bool:
    return bool(config.DATABASE_URL)


def _pg():
    import psycopg
    c = psycopg.connect(config.DATABASE_URL, connect_timeout=15, autocommit=True)
    c.execute("CREATE TABLE IF NOT EXISTS didi_snapshot (id INT PRIMARY KEY, data BYTEA NOT NULL, "
              "saved_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    return c


def restore() -> bool:
    """Put the saved copy in place before anything opens the database. True when one was restored."""
    if not enabled():
        return False
    with _pg() as c:
        r = c.execute("SELECT data FROM didi_snapshot WHERE id = 1").fetchone()
    if not r:
        log.warning("no saved database yet; starting fresh")
        return False
    p = config.DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    for extra in (p.with_name(p.name + "-wal"), p.with_name(p.name + "-shm"), p):
        extra.unlink(missing_ok=True)
    p.write_bytes(bytes(r[0]))
    log.warning("restored saved database (%d KB)", len(r[0]) // 1024)
    return True


def save() -> None:
    """Copy the live database (a consistent snapshot, WAL included) into Postgres."""
    with _lock:
        src, mem = sqlite3.connect(config.DB_PATH, timeout=10), sqlite3.connect(":memory:")
        try:
            src.backup(mem)
            data = mem.serialize()
        finally:
            src.close()
            mem.close()
        with _pg() as c:
            c.execute("INSERT INTO didi_snapshot (id, data, saved_at) VALUES (1, %s, now()) "
                      "ON CONFLICT (id) DO UPDATE SET data = excluded.data, saved_at = now()", (data,))


def mark_dirty() -> None:
    if enabled():
        _dirty.set()


def _loop() -> None:
    while not _stop.is_set():
        if not _dirty.wait(1):
            continue
        time.sleep(3)                       # gather a burst of writes into one save
        _dirty.clear()
        try:
            save()
        except Exception:
            log.exception("saving the database copy failed; will retry")
            _dirty.set()
            _stop.wait(10)


def start() -> None:
    global _thread
    if enabled() and _thread is None:
        _thread = threading.Thread(target=_loop, name="db-backup", daemon=True)
        _thread.start()


def stop() -> None:
    """Shutdown: one last save so nothing written in the final seconds is lost."""
    if not enabled():
        return
    _stop.set()
    try:
        save()
        log.warning("saved database copy on shutdown")
    except Exception:
        log.exception("final database save failed")

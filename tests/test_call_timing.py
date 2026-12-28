"""The morning briefing call must not ring on top of another call."""
from datetime import timedelta

from app.db import now, tx
from app.services import briefing


def _due(conn, sid):
    return sid in [s["id"] for s in briefing.due_for_call(conn, "09:00")]


def test_new_shop_gets_first_briefing_tomorrow(seeded):
    with tx() as conn:
        conn.execute("UPDATE sellers SET created_at=?, call_time='08:00' WHERE id=?",
                     (now().isoformat(timespec="seconds"), seeded))
        conn.execute("DELETE FROM calls WHERE seller_id=?", (seeded,))
        assert not _due(conn, seeded)          # signed up today: today's call is the setup call


def test_briefing_due_for_an_older_shop(seeded):
    with tx() as conn:
        conn.execute("UPDATE sellers SET created_at=?, call_time='08:00' WHERE id=?",
                     ((now() - timedelta(days=3)).isoformat(timespec="seconds"), seeded))
        conn.execute("DELETE FROM calls WHERE seller_id=?", (seeded,))
        assert _due(conn, seeded)


def test_no_briefing_right_after_another_call(seeded):
    with tx() as conn:
        conn.execute("UPDATE sellers SET created_at=?, call_time='08:00' WHERE id=?",
                     ((now() - timedelta(days=3)).isoformat(timespec="seconds"), seeded))
        conn.execute("DELETE FROM calls WHERE seller_id=?", (seeded,))
        ts = (now() - timedelta(minutes=5)).isoformat(timespec="seconds")
        conn.execute("INSERT INTO calls (seller_id, kind, status, created_at, updated_at) VALUES (?,?,?,?,?)",
                     (seeded, "setup", "dialling", ts, ts))
        assert not _due(conn, seeded)          # her setup call is still ringing
        old = (now() - timedelta(minutes=40)).isoformat(timespec="seconds")
        conn.execute("UPDATE calls SET created_at=? WHERE seller_id=?", (old, seeded))
        assert _due(conn, seeded)

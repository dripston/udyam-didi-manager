"""Recording a batch by voice: packets or kilos, a correction replaces the amount, never adds to it."""
from fastapi.testclient import TestClient

from app.db import row, tx
from app.main import app

H = {"X-Didi-Key": "test-key"}


def _rec(c, sid, **kw):
    return c.post("/voice/record-batch", json={"seller_id": sid, "product": "mango pickle", **kw}, headers=H).json()


def _batches(sid):
    with tx() as conn:
        return conn.execute("SELECT COUNT(*) FROM batches b JOIN products p ON p.id=b.product_id "
                            "WHERE p.seller_id=?", (sid,)).fetchone()[0]


def _pack_kg(sid):
    with tx() as conn:
        return row(conn.execute("SELECT s.qty FROM skus s JOIN products p ON p.id=s.product_id WHERE p.seller_id=? "
                                "AND p.name LIKE '%ango%' AND s.active=1 ORDER BY s.id", (sid,)))["qty"]


def test_packets_are_turned_into_kilos(seeded):
    with TestClient(app) as c:
        r = _rec(c, seeded, quantity=10, unit="packets")
    assert r["ok"], r
    assert f"{10 * _pack_kg(seeded):g} kg" in r["say"] and "10 packs" in r["say"]


def test_correction_replaces_the_amount(seeded):
    with TestClient(app) as c:
        n = _batches(seeded)
        assert _rec(c, seeded, quantity=5, unit="kg")["ok"]
        r = _rec(c, seeded, quantity=2.5, unit="kg", correction=True)
    assert r["ok"] and "Corrected batch" in r["say"] and "from 5 to 2.5" in r["say"]
    assert _batches(seeded) == n + 1                      # one batch, 2.5 kg: not 5 + 2.5


def test_second_batch_minutes_later_must_be_confirmed(seeded):
    with TestClient(app) as c:
        n = _batches(seeded)
        assert _rec(c, seeded, quantity=5)["ok"]
        r = _rec(c, seeded, quantity=2.5)                 # no flag: the code refuses to guess
        assert r["ok"] is False and "correction" in r["say"] and _batches(seeded) == n + 1
        r = _rec(c, seeded, quantity=2.5, separate=True)  # she said it is another batch
        assert r["ok"] and _batches(seeded) == n + 2

"""Telegram shop: up to 12 quantity buttons, and feedback buttons after delivery."""
from app.db import row, rows, tx
from app.services import briefing, orders, telegram_shop


def _sku(conn, sid):
    return row(conn.execute("SELECT s.id FROM skus s JOIN products p ON p.id=s.product_id "
                            "WHERE p.seller_id=? AND s.active=1", (sid,)))["id"]


def test_quantity_buttons_go_to_twelve(seeded):
    with tx() as conn:
        s = orders.seller(conn, seeded)
        _, kb = telegram_shop._product(conn, s, _sku(conn, seeded))
    labels = [b["text"] for r in kb["inline_keyboard"] for b in r]
    assert "12" in labels and "13" not in labels


def test_feedback_is_saved_and_read_in_the_briefing(seeded):
    with tx() as conn:
        s = orders.seller(conn, seeded)
        cid = orders.get_or_create_customer(conn, seeded, "tg:555", "Asha")["id"]
        oid = orders.create_order(conn, seeded, cid, [{"sku_id": _sku(conn, seeded), "packs": 1}],
                                  channel="manual")["order_id"]
        text, _ = telegram_shop._feedback(conn, s, cid, oid, 3)
        assert "Thank you" in text
        text, _ = telegram_shop._feedback(conn, s, cid, oid, 1)
        assert "type what went wrong" in text
        fb = rows(conn.execute("SELECT text FROM events WHERE seller_id=? AND kind='feedback'", (seeded,)))
        assert any("Asha loved it" in f["text"] for f in fb)
    with tx() as conn:
        say = briefing.compose(conn, seeded, mark_read=False)["say"]
        say = " ".join(say) if isinstance(say, list) else say
    assert "Customer feedback" in say and "loved it" in say

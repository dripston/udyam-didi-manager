"""Daily customer follow-ups: reorder reminders and gentle payment reminders.

Each reminder is sent at most once per order, so customers are never nagged.
"""
from datetime import date, timedelta

from .. import config
from ..db import now_iso, row, rows, today
from . import messaging, orders


def _sent(conn, customer_id: int, ref: str, kind: str) -> bool:
    return row(conn.execute("SELECT 1 FROM reminders WHERE customer_id=? AND ref=? AND kind=?",
                            (customer_id, ref, kind))) is not None


def _mark(conn, customer_id: int, ref: str, kind: str) -> None:
    conn.execute("INSERT INTO reminders (customer_id, ref, kind, sent_at) VALUES (?,?,?,?)",
                 (customer_id, ref, kind, now_iso()))


def reorder_reminders(conn, seller_id: str) -> int:
    """'Your pickle should be running out; shall I send another?' Sent once per delivered order,
    when the expected use-up time (reorder_days, scaled by how much was bought) has passed."""
    s = orders.seller(conn, seller_id)
    if orders.is_paused(s):
        return 0
    lines = rows(conn.execute(
        "SELECT o.id AS order_id, o.customer_id, o.created_at, c.name, i.packs, sk.qty, sk.label, "
        "p.name AS product, p.reorder_days, p.id AS product_id FROM orders o "
        "JOIN customers c ON c.id=o.customer_id JOIN order_items i ON i.order_id=o.id "
        "JOIN skus sk ON sk.id=i.sku_id JOIN products p ON p.id=sk.product_id "
        "WHERE o.seller_id=? AND o.status='delivered' AND o.replacement_of IS NULL", (seller_id,)))
    sent = 0
    for ln in lines:
        ref = f"order:{ln['order_id']}:product:{ln['product_id']}"
        if _sent(conn, ln["customer_id"], ref, "reorder"):
            continue
        # A bigger purchase lasts longer: scale by quantity relative to the smallest pack.
        smallest = conn.execute("SELECT MIN(qty) FROM skus WHERE product_id=?",
                                (ln["product_id"],)).fetchone()[0] or ln["qty"]
        days = ln["reorder_days"] * max(1.0, (ln["packs"] * ln["qty"]) / smallest) ** 0.7
        bought = date.fromisoformat(ln["created_at"][:10])
        if today() < bought + timedelta(days=int(days)):
            continue
        # Skip if they already ordered this product again since.
        again = row(conn.execute(
            "SELECT 1 FROM orders o JOIN order_items i ON i.order_id=o.id JOIN skus sk ON sk.id=i.sku_id "
            "WHERE o.customer_id=? AND sk.product_id=? AND o.id>? AND o.status!='cancelled'",
            (ln["customer_id"], ln["product_id"], ln["order_id"])))
        if not again:
            messaging.send(conn, seller_id, ln["customer_id"],
                           f"Namaste {ln['name'] or ''}! Your {ln['product']} from {s['name']} may be "
                           "running low. Shall I keep another one ready for you? Just reply here.",
                           kind="reorder")
            sent += 1
        _mark(conn, ln["customer_id"], ref, "reorder")
    return sent


def payment_reminders(conn, seller_id: str) -> int:
    s = orders.seller(conn, seller_id)
    cutoff = (today() - timedelta(days=config.PAYMENT_OVERDUE_DAYS)).isoformat()
    sent = 0
    for d in orders.pending_payments(conn, seller_id):
        if d["payment_status"] != "unpaid" or d["created_at"][:10] > cutoff:
            continue
        o = row(conn.execute("SELECT customer_id FROM orders WHERE id=?", (d["id"],)))
        ref = f"order:{d['id']}"
        if _sent(conn, o["customer_id"], ref, "payment"):
            continue
        link = orders.upi_link(s, d["total"], d["id"])
        messaging.send(conn, seller_id, o["customer_id"],
                       f"Namaste {d['customer'] or ''}, a gentle reminder: Rs {d['total']:g} for order "
                       f"{d['id']} is pending." + (f" Pay by UPI: {link}" if link else ""),
                       kind="payment")
        _mark(conn, o["customer_id"], ref, "payment")
        sent += 1
    return sent

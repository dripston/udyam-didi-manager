"""Customers, quotes, orders and payments, with the seller's limits enforced here in code.

Limits:
- Price: never above the list price, never below her minimum. A discount is allowed only on
  bulk orders (bulk_min_packs or more) and only up to max_discount_pct.
- Stock: an order is accepted only if sellable stock covers it right now.
- Capacity: while she has paused orders, nothing new is accepted.
- Size: orders above bulk_order_limit_packs need her approval first.
- Money: payment goes only by UPI to her own UPI id. A customer saying "paid" marks the order
  'claimed'; only the seller confirms 'paid'.
"""
import json
import math
from datetime import date, timedelta
from urllib.parse import quote

from .. import config
from ..db import log_event, now, now_iso, row, rows, today
from . import BusinessRuleError, NeedsSellerApproval, inventory, messaging


# ---------- sellers & customers ----------

def seller(conn, seller_id: str) -> dict:
    s = row(conn.execute("SELECT * FROM sellers WHERE id=?", (seller_id,)))
    if not s:
        raise BusinessRuleError(f"Unknown seller {seller_id}.")
    return s


def is_paused(s: dict) -> bool:
    return bool(s["paused_until"]) and s["paused_until"] >= today().isoformat()


def get_or_create_customer(conn, seller_id: str, phone: str, name: str | None = None) -> dict:
    phone = normalize_phone(phone)
    c = row(conn.execute("SELECT * FROM customers WHERE seller_id=? AND phone=?", (seller_id, phone)))
    if c:
        if name and not c["name"]:
            conn.execute("UPDATE customers SET name=? WHERE id=?", (name, c["id"]))
            c["name"] = name
        return c
    cur = conn.execute("INSERT INTO customers (seller_id, name, phone, created_at) VALUES (?,?,?,?)",
                       (seller_id, name, phone, now_iso()))
    return row(conn.execute("SELECT * FROM customers WHERE id=?", (cur.lastrowid,)))


def normalize_phone(phone: str) -> str:
    if phone.startswith(("tg:", "walkin:")):    # Telegram chat / walk-in: not a phone number
        return phone
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return "+" + digits


def find_customer(conn, seller_id: str, name: str) -> dict:
    import difflib
    custs = rows(conn.execute("SELECT * FROM customers WHERE seller_id=? AND name IS NOT NULL",
                              (seller_id,)))
    names = [c["name"] for c in custs]
    hit = difflib.get_close_matches(name, names, n=1, cutoff=0.6) or \
        [n for n in names if name.lower() in n.lower()][:1]
    if not hit:
        raise BusinessRuleError(f"No customer called {name}.")
    return next(c for c in custs if c["name"] == hit[0])


# ---------- pricing ----------

def quote_price(s: dict, sku_row: dict, packs: int, offered_unit_price: float | None = None) -> dict:
    """The price Didi may agree to. Pure function: all negotiation limits live here."""
    if packs <= 0:
        raise BusinessRuleError("The number of packs must be at least one.")
    listp, floor = sku_row["price"], sku_row["min_price"]
    bulk = packs >= s["bulk_min_packs"]
    best = max(floor, math.ceil(listp * (1 - s["max_discount_pct"] / 100))) if bulk else listp
    if offered_unit_price is None or offered_unit_price >= listp:
        unit, accepted, note = listp, True, "list price"
    elif offered_unit_price >= best:
        unit, accepted, note = math.ceil(offered_unit_price), True, "bulk discount accepted"
    else:
        unit, accepted = best, False
        note = (f"lowest possible for {packs} packs is Rs {best:g} each" if bulk else
                f"discount only on {s['bulk_min_packs']} or more packs; price is Rs {listp:g}")
    return {"unit_price": unit, "accepted": accepted, "note": note,
            "total": unit * packs, "list_price": listp}


def upi_link(s: dict, amount: float, order_id: int) -> str | None:
    if not s["upi_id"]:
        return None
    return (f"upi://pay?pa={quote(s['upi_id'])}&pn={quote(s['name'])}"
            f"&am={amount:.2f}&cu=INR&tn={quote(f'Order {order_id}')}")


# ---------- orders ----------

def create_order(conn, seller_id: str, customer_id: int, items: list[dict],
                 delivery_mode: str = "pickup", channel: str = "whatsapp",
                 notes: str | None = None, skip_approval: bool = False,
                 replacement_of: int | None = None) -> dict:
    """items: [{sku_id, packs, unit_price?}]. Validates every limit, then reserves stock."""
    s = seller(conn, seller_id)
    if is_paused(s) and not replacement_of:
        raise BusinessRuleError(
            f"{s['name']} is not taking new orders until {date.fromisoformat(s['paused_until']):%d %b}.")
    if not items:
        raise BusinessRuleError("The order has no items.")

    lines, total_packs = [], 0
    for it in items:
        sk = inventory.sku(conn, int(it["sku_id"]))
        if not sk or sk["seller_id"] != seller_id or not sk["active"]:
            raise BusinessRuleError("That product is not available.")
        packs = int(it["packs"])
        if replacement_of:
            q = {"unit_price": 0.0, "accepted": True}
        else:
            q = quote_price(s, sk, packs, it.get("unit_price"))
            if not q["accepted"]:
                raise BusinessRuleError(f"Price not allowed: {q['note']}.")
        lines.append((sk, packs, q["unit_price"]))
        total_packs += packs

    if total_packs > s["bulk_order_limit_packs"] and not skip_approval and not replacement_of:
        payload = {"customer_id": customer_id, "items": items, "delivery_mode": delivery_mode,
                   "channel": channel, "notes": notes}
        cur = conn.execute(
            "INSERT INTO issues (seller_id, type, customer_id, description, payload, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (seller_id, "bulk_approval", customer_id,
             f"Bulk order of {total_packs} packs needs approval: " +
             ", ".join(f"{p} x {sk['product_name']} {sk['label']}" for sk, p, _ in lines),
             json.dumps(payload), now_iso()))
        raise NeedsSellerApproval(
            f"An order of {total_packs} packs is large, so {s['name']} confirms it herself. "
            "The customer hears back after she decides.", cur.lastrowid)

    # Stock check for the whole order before touching anything. Beyond her stock it is made to order:
    # accepted, ready a little later, and Didi calls her with what to cook (services/production.py).
    need: dict[int, float] = {}
    for sk, packs, _ in lines:
        need[sk["product_id"]] = need.get(sk["product_id"], 0) + packs * sk["qty"]
    made_to_order = False
    for pid, qty in need.items():
        gap = qty - inventory.available_qty(conn, pid)
        if gap > 1e-9:
            p = row(conn.execute("SELECT name, unit, max_batch_qty FROM products WHERE id=?", (pid,)))
            if gap > p["max_batch_qty"] * 3 or replacement_of:
                sk = next(l[0] for l in lines if l[0]["product_id"] == pid)
                have = inventory.packs_available(conn, sk)
                raise BusinessRuleError(
                    f"Only {have} pack(s) of {sk['product_name']} {sk['label']} in stock, and that is more "
                    f"than {s['name']} can make at once. Please order fewer packs.")
            made_to_order = True

    total = sum(p * u for _, p, u in lines)
    if delivery_mode == "delivery" and not replacement_of:
        total += s["delivery_fee"]
    if not replacement_of and channel != "manual":
        dup = row(conn.execute(
            "SELECT id FROM orders WHERE seller_id=? AND customer_id=? AND total=? AND status!='cancelled' "
            "AND created_at>=?", (seller_id, customer_id, total,
                                  (now() - timedelta(minutes=30)).isoformat(timespec="seconds"))))
        if dup:
            raise BusinessRuleError(f"This customer already placed the same order a few minutes ago "
                                    f"(order {dup['id']}). Not placing it twice.")
    due = today() + timedelta(days=config.MAKE_DAYS if made_to_order else 1)
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO orders (seller_id, customer_id, status, channel, delivery_mode, due_date, total,"
        " payment_status, replacement_of, notes, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (seller_id, customer_id, "confirmed", channel, delivery_mode, due.isoformat(), total,
         "paid" if replacement_of else "unpaid", replacement_of, notes, ts, ts))
    order_id = cur.lastrowid
    for sk, packs, unit in lines:
        ic = conn.execute(
            "INSERT INTO order_items (order_id, sku_id, packs, unit_price, line_total) VALUES (?,?,?,?,?)",
            (order_id, sk["id"], packs, unit, packs * unit))
        want = round(packs * sk["qty"], 3)
        got = sum(t["qty"] for t in inventory.allocate(conn, ic.lastrowid, sk["product_id"], want, allow_short=True))
        if want - got > 1e-9:
            conn.execute("UPDATE order_items SET to_make_qty=? WHERE id=?", (round(want - got, 3), ic.lastrowid))

    cust = row(conn.execute("SELECT name, phone FROM customers WHERE id=?", (customer_id,)))
    summary = ", ".join(f"{p} x {sk['product_name']} {sk['label']}" for sk, p, _ in lines)
    if delivery_mode == "delivery" and s["delivery_fee"] and not replacement_of:
        summary += f" + delivery Rs {s['delivery_fee']:g}"
    log_event(conn, seller_id, "promise",
              f"Order {order_id} for {cust['name'] or cust['phone']}: {summary}, Rs {total:g}, "
              f"promised ready by {due:%d %b} ({delivery_mode})."
              + (" Part of it has to be made first." if made_to_order else ""))
    if made_to_order and channel != "manual":
        from . import production
        production.schedule(seller_id)
    return {"order_id": order_id, "total": total, "due_date": due.isoformat(), "summary": summary,
            "made_to_order": made_to_order,
            "upi_link": None if replacement_of else upi_link(s, total, order_id)}


def get_order(conn, seller_id: str, order_id: int) -> dict:
    o = row(conn.execute(
        "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone FROM orders o "
        "JOIN customers c ON c.id=o.customer_id WHERE o.id=? AND o.seller_id=?", (order_id, seller_id)))
    if not o:
        raise BusinessRuleError(f"No order number {order_id}.")
    o["items"] = rows(conn.execute(
        "SELECT i.packs, i.unit_price, s.label, p.name AS product FROM order_items i "
        "JOIN skus s ON s.id=i.sku_id JOIN products p ON p.id=s.product_id WHERE i.order_id=?",
        (order_id,)))
    return o


def find_open_order(conn, seller_id: str, order_ref: str | None, customer_name: str | None) -> dict:
    """Resolve 'order 14' or 'Meena's order' to one open order."""
    if order_ref:
        digits = "".join(ch for ch in str(order_ref) if ch.isdigit())
        if digits:
            return get_order(conn, seller_id, int(digits))
    if customer_name:
        c = find_customer(conn, seller_id, customer_name)
        o = row(conn.execute(
            "SELECT id FROM orders WHERE seller_id=? AND customer_id=? AND status IN "
            "('confirmed','packed','shipped') ORDER BY due_date, id LIMIT 1", (seller_id, c["id"])))
        if not o:
            raise BusinessRuleError(f"{c['name']} has no open order.")
        return get_order(conn, seller_id, o["id"])
    raise BusinessRuleError("Say the order number or the customer's name.")


def _touch(conn, order_id: int, **fields) -> None:
    sets = ", ".join(f"{k}=?" for k in fields) + ", updated_at=?"
    conn.execute(f"UPDATE orders SET {sets} WHERE id=?", (*fields.values(), now_iso(), order_id))


def update_order(conn, seller_id: str, order: dict, action: str, days: int | None = None) -> str:
    """The seller's decision about an order. Tells the customer and returns what happened."""
    oid, cid, name = order["id"], order["customer_id"], order["customer_name"] or "the customer"
    if order["status"] in ("cancelled", "delivered") and action != "payment_received":
        raise BusinessRuleError(f"Order {oid} is already {order['status']}.")
    if action == "delay":
        days = max(1, int(days or 1))
        new_due = max(date.fromisoformat(order["due_date"]), today()) + timedelta(days=days)
        _touch(conn, oid, due_date=new_due.isoformat())
        messaging.send(conn, seller_id, cid,
                       f"Namaste {name}, your order {oid} will be ready on {new_due:%d %b} instead. "
                       "Sorry for the wait.", kind="update")
        log_event(conn, seller_id, "promise", f"Order {oid} moved to {new_due:%d %b}; {name} informed.")
        return f"Order {oid} moved to {new_due:%d %b}. {name} has been told."
    if action == "cancel":
        inventory.release_order_stock(conn, oid)
        _touch(conn, oid, status="cancelled")
        refund = " Any payment is refunded by her directly." if order["payment_status"] == "paid" else ""
        messaging.send(conn, seller_id, cid,
                       f"Namaste {name}, sorry, order {oid} has been cancelled.{refund}", kind="update")
        if order["payment_status"] == "paid":
            conn.execute(
                "INSERT INTO issues (seller_id, type, order_id, customer_id, description, created_at) "
                "VALUES (?,?,?,?,?,?)", (seller_id, "refund_due", oid, cid,
                                         f"Refund Rs {order['total']:g} to {name} for cancelled order {oid}.",
                                         now_iso()))
        return f"Order {oid} cancelled and stock returned. {name} has been told."
    if action == "packed":
        _touch(conn, oid, status="packed")
        how = "is ready for pickup" if order["delivery_mode"] == "pickup" else "is packed and leaves soon"
        messaging.send(conn, seller_id, cid, f"Namaste {name}, your order {oid} {how}.", kind="update")
        return f"Order {oid} marked packed. {name} has been told."
    if action == "delivered":
        _touch(conn, oid, status="delivered")
        messaging.send(conn, seller_id, cid,
                       f"Thank you {name}! Order {oid} is delivered. Enjoy, and tell us how you liked it.",
                       kind="update", buttons=[
                           [{"text": "😋 Loved it", "callback_data": f"fb:{oid}:3"},
                            {"text": "🙂 It was OK", "callback_data": f"fb:{oid}:2"}],
                           [{"text": "😟 Something was wrong", "callback_data": f"fb:{oid}:1"}]])
        return f"Order {oid} marked delivered."
    if action == "payment_received":
        _touch(conn, oid, payment_status="paid", paid_at=now_iso())
        messaging.send(conn, seller_id, cid, f"Payment for order {oid} received. Thank you, {name}!",
                       kind="update")
        return f"Payment for order {oid} marked received."
    raise BusinessRuleError(f"Unknown action {action}.")


def claim_payment(conn, seller_id: str, order_id: int) -> str:
    """Customer says they paid. Only the seller can confirm it."""
    o = get_order(conn, seller_id, order_id)
    if o["payment_status"] == "paid":
        return "already_paid"
    _touch(conn, order_id, payment_status="claimed")
    return "claimed"


def pending_payments(conn, seller_id: str) -> list[dict]:
    return rows(conn.execute(
        "SELECT o.id, o.total, o.payment_status, o.created_at, c.name AS customer, c.phone FROM orders o "
        "JOIN customers c ON c.id=o.customer_id WHERE o.seller_id=? AND o.status!='cancelled' "
        "AND o.payment_status IN ('unpaid','claimed') AND o.replacement_of IS NULL "
        "ORDER BY o.created_at", (seller_id,)))


def to_pack(conn, seller_id: str, by: date | None = None) -> list[dict]:
    by = by or today() + timedelta(days=1)
    out = rows(conn.execute(
        "SELECT o.id, o.due_date, o.delivery_mode, c.name AS customer FROM orders o "
        "JOIN customers c ON c.id=o.customer_id WHERE o.seller_id=? AND o.status='confirmed' "
        "AND o.due_date<=? ORDER BY o.due_date, o.id", (seller_id, by.isoformat())))
    for o in out:
        o["items"] = ", ".join(
            f"{r['packs']} x {r['product']} {r['label']}" for r in rows(conn.execute(
                "SELECT i.packs, s.label, p.name AS product FROM order_items i JOIN skus s ON s.id=i.sku_id "
                "JOIN products p ON p.id=s.product_id WHERE i.order_id=?", (o["id"],))))
    return out


def earnings(conn, seller_id: str, start: date, end: date) -> float:
    """Money received (paid orders) between two dates, inclusive."""
    v = conn.execute(
        "SELECT COALESCE(SUM(total),0) FROM orders WHERE seller_id=? AND payment_status='paid' "
        "AND replacement_of IS NULL AND substr(paid_at,1,10) BETWEEN ? AND ?",
        (seller_id, start.isoformat(), end.isoformat())).fetchone()[0]
    return float(v)

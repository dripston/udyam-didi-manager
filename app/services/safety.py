"""Complaints, food safety and the seller's decisions.

Health complaint: the batches that went into that order are put on hold at once (they stop
selling), every other customer who received those batches is warned, and the seller gets an
urgent call. Didi gives no medical advice. Releasing a batch or deciding a refund is always
the seller's call.
"""
import json

from ..db import log_event, now_iso, row, rows
from . import BusinessRuleError, messaging, orders, sarvam_calls

HEALTH_WORDS = ("sick", "ill", "vomit", "loose motion", "diarrh", "stomach", "pain", "allerg",
                "rash", "hospital", "doctor", "fever", "food poison", "ulti", "dast", "bimar",
                "pet dard", "tabiyat")


def looks_like_health(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in HEALTH_WORDS)


def batches_in_order(conn, order_id: int) -> list[dict]:
    return rows(conn.execute(
        "SELECT DISTINCT b.* FROM allocations a JOIN order_items i ON i.id=a.order_item_id "
        "JOIN batches b ON b.id=a.batch_id WHERE i.order_id=?", (order_id,)))


def customers_of_batch(conn, batch_id: int, exclude_customer: int | None = None) -> list[dict]:
    return rows(conn.execute(
        "SELECT DISTINCT c.*, o.id AS order_id FROM allocations a JOIN order_items i ON i.id=a.order_item_id "
        "JOIN orders o ON o.id=i.order_id JOIN customers c ON c.id=o.customer_id "
        "WHERE a.batch_id=? AND o.status!='cancelled' AND c.id!=COALESCE(?, -1)",
        (batch_id, exclude_customer)))


def report_complaint(conn, seller_id: str, customer_id: int, description: str,
                     order_id: int | None = None, health: bool | None = None) -> dict:
    """Record a complaint. Returns what the customer should be told and what was done."""
    s = orders.seller(conn, seller_id)
    health = looks_like_health(description) if health is None else health
    if order_id is None:      # assume their most recent order
        o = row(conn.execute("SELECT id FROM orders WHERE seller_id=? AND customer_id=? "
                             "AND status!='cancelled' ORDER BY id DESC LIMIT 1", (seller_id, customer_id)))
        order_id = o["id"] if o else None

    held, warned = [], 0
    if health and order_id:
        for b in batches_in_order(conn, order_id):
            if b["status"] == "active":
                conn.execute("UPDATE batches SET status='hold', note=? WHERE id=?",
                             (f"Health complaint on order {order_id}", b["id"]))
            held.append(b["code"])
            for c in customers_of_batch(conn, b["id"], exclude_customer=customer_id):
                messaging.send(conn, seller_id, c["id"],
                               f"Namaste {c['name'] or ''}, a precaution from {s['name']}: please do not "
                               f"use the product from order {c['order_id']} (batch {b['code']}) until we "
                               "check it. We will message you soon. If you feel unwell, please see a doctor.",
                               kind="recall")
                warned += 1

    cur = conn.execute(
        "INSERT INTO issues (seller_id, type, severity, order_id, customer_id, batch_id, description, "
        "payload, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (seller_id, "health" if health else "complaint", "urgent" if health else "normal",
         order_id, customer_id, None, description,
         json.dumps({"held_batches": held, "customers_warned": warned}), now_iso()))
    issue_id = cur.lastrowid
    log_event(conn, seller_id, "issue",
              f"{'HEALTH ' if health else ''}Complaint {issue_id} on order {order_id}: {description}"
              + (f". Batches on hold: {', '.join(held)}; {warned} other customers warned." if held else ""))
    if health:
        sarvam_calls.place_call(conn, s, "urgent", f"Health complaint {issue_id} on order {order_id}")
        tell = ("I am very sorry. Please stop using the product. If you feel unwell, please see a doctor "
                f"straight away. {s['name']} is being told right now and will get back to you.")
    else:
        tell = f"Sorry about this. I have noted it, and {s['name']} will decide what to do by tomorrow."
    return {"issue_id": issue_id, "health": health, "held_batches": held,
            "customers_warned": warned, "tell_customer": tell}


def open_issues(conn, seller_id: str) -> list[dict]:
    return rows(conn.execute(
        "SELECT i.*, c.name AS customer FROM issues i LEFT JOIN customers c ON c.id=i.customer_id "
        "WHERE i.seller_id=? AND i.status='open' ORDER BY i.severity='urgent' DESC, i.id",
        (seller_id,)))


def resolve_issue(conn, seller_id: str, issue_id: int, decision: str, note: str | None = None) -> str:
    """decision: refund | resend | reject | approve | release_batch | discard_batch | done."""
    i = row(conn.execute("SELECT * FROM issues WHERE id=? AND seller_id=?", (issue_id, seller_id)))
    if not i:
        raise BusinessRuleError(f"No issue number {issue_id}.")
    if i["status"] != "open":
        raise BusinessRuleError(f"Issue {issue_id} is already decided.")
    cid, oid = i["customer_id"], i["order_id"]
    s = orders.seller(conn, seller_id)
    said = ""

    if decision == "approve":
        if i["type"] != "bulk_approval":
            raise BusinessRuleError("Only bulk orders are approved this way.")
        p = json.loads(i["payload"])
        res = orders.create_order(conn, seller_id, p["customer_id"], p["items"], p["delivery_mode"],
                                  p["channel"], p.get("notes"), skip_approval=True)
        msg = (f"Good news! {s['name']} accepted your order {res['order_id']}: {res['summary']}, "
               f"total Rs {res['total']:g}.")
        if res["upi_link"]:
            msg += f" Pay by UPI: {res['upi_link']}"
        messaging.send(conn, seller_id, cid, msg, kind="update")
        said = f"Bulk order approved as order {res['order_id']}; customer told."
    elif decision == "reject":
        text = ("Sorry, she cannot take this order right now." if i["type"] == "bulk_approval"
                else "She has looked into it. Sorry for the trouble.")
        messaging.send(conn, seller_id, cid, f"Namaste, from {s['name']}: {text}", kind="update")
        said = "Customer told politely."
    elif decision == "refund":
        if not oid:
            raise BusinessRuleError("This issue has no order to refund.")
        o = orders.get_order(conn, seller_id, oid)
        conn.execute("UPDATE orders SET payment_status='refunded', updated_at=? WHERE id=?", (now_iso(), oid))
        messaging.send(conn, seller_id, cid,
                       f"{s['name']} is refunding Rs {o['total']:g} for order {oid}. Sorry for the trouble.",
                       kind="update")
        said = f"Refund of Rs {o['total']:g} for order {oid} noted; she sends it by UPI herself. Customer told."
    elif decision == "resend":
        if not oid:
            raise BusinessRuleError("This issue has no order to resend.")
        o = orders.get_order(conn, seller_id, oid)
        items = rows(conn.execute("SELECT sku_id, packs FROM order_items WHERE order_id=?", (oid,)))
        res = orders.create_order(conn, seller_id, o["customer_id"], items, o["delivery_mode"],
                                  "replacement", f"Replacement for order {oid}", replacement_of=oid)
        messaging.send(conn, seller_id, cid,
                       f"{s['name']} is sending a replacement for order {oid}, free of cost, ready by "
                       f"{res['due_date']}.", kind="update")
        said = f"Replacement order {res['order_id']} created; customer told."
    elif decision in ("release_batch", "discard_batch"):
        p = json.loads(i["payload"] or "{}")
        codes = p.get("held_batches", [])
        if not codes:
            raise BusinessRuleError("No batch is on hold for this issue.")
        status = "active" if decision == "release_batch" else "recalled"
        for code in codes:
            conn.execute("UPDATE batches SET status=? WHERE code=? AND status='hold'", (status, code))
            if decision == "discard_batch":
                b = row(conn.execute("SELECT id FROM batches WHERE code=?", (code,)))
                for c in customers_of_batch(conn, b["id"]):
                    messaging.send(conn, seller_id, c["id"],
                                   f"From {s['name']}: please throw away the product from batch {code}. "
                                   "She will replace it or refund you.", kind="recall")
        said = (f"Batch {', '.join(codes)} back on sale." if status == "active"
                else f"Batch {', '.join(codes)} withdrawn; its customers told to discard it.")
    elif decision == "done":
        said = "Marked done."
    else:
        raise BusinessRuleError(f"Unknown decision {decision}.")

    # A health issue needs two decisions: the batch (release/discard) and the customer
    # (refund/resend/reject). It stays open until both are made.
    payload = json.loads(i["payload"] or "{}")
    if i["type"] == "health" and decision != "done":
        key = "batch_decision" if decision in ("release_batch", "discard_batch") else "customer_decision"
        payload[key] = decision
        conn.execute("UPDATE issues SET payload=? WHERE id=?", (json.dumps(payload), issue_id))
        needs_batch = bool(payload.get("held_batches")) and "batch_decision" not in payload
        needs_customer = "customer_decision" not in payload
        if needs_batch or needs_customer:
            log_event(conn, seller_id, "decision", f"Issue {issue_id}: {decision}. {said}")
            still = "what to do with the batch" if needs_batch else "refund or replacement for the customer"
            return f"{said} Issue {issue_id} still needs her decision on {still}."
    resolution = f"{decision}: {note or said}"
    if i["type"] == "health":
        resolution = f"batch: {payload.get('batch_decision', '-')}; customer: {payload.get('customer_decision', decision)}"
    conn.execute("UPDATE issues SET status='resolved', resolution=?, resolved_at=? WHERE id=?",
                 (resolution, now_iso(), issue_id))
    log_event(conn, seller_id, "decision", f"Issue {issue_id}: {decision}. {said}")
    return said


def batch_trace(conn, seller_id: str, code: str) -> dict:
    """Everything about one batch: who got it, and how much is left."""
    b = row(conn.execute(
        "SELECT b.*, p.name AS product, p.unit FROM batches b JOIN products p ON p.id=b.product_id "
        "WHERE b.code=? AND p.seller_id=?", (code.upper(), seller_id)))
    if not b:
        raise BusinessRuleError(f"No batch {code}.")
    b["customers"] = [{"name": c["name"], "phone": c["phone"], "order_id": c["order_id"]}
                      for c in customers_of_batch(conn, b["id"])]
    return b

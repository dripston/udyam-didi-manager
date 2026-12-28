"""The morning briefing and answers to the seller's questions.

Each function returns structured data plus `say`: short plain English sentences the voice
agent turns into natural speech in her language. Numbers are computed here, never by the LLM.
"""
from datetime import date, timedelta

from ..db import now, rows, today
from . import inventory, orders, safety


def _d(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%d %B").lstrip("0")


def amount(q: float, unit: str) -> str:
    """Spoken amounts: under a kilo or litre in grams or ml ("250 grams", not "0.25 kg")."""
    if unit in ("kg", "litre", "l") and 0 < q < 1:
        return f"{round(q * 1000):g} {'grams' if unit == 'kg' else 'ml'}"
    return f"{q:g} {unit}"


def _rupees(x: float) -> str:
    return f"{x:,.0f} rupees"


def compose(conn, seller_id: str, mark_read: bool = True) -> dict:
    s = orders.seller(conn, seller_id)
    t = today()
    inventory.expire_batches(conn)

    pack = orders.to_pack(conn, seller_id, by=t + timedelta(days=1))
    plans = [inventory.stock_plan(conn, p) for p in inventory.products(conn, seller_id)]
    expiring = inventory.expiring_soon(conn, seller_id)
    yesterday = orders.earnings(conn, seller_id, t - timedelta(days=1), t - timedelta(days=1))
    week = orders.earnings(conn, seller_id, t - timedelta(days=6), t)
    dues = orders.pending_payments(conn, seller_id)
    claimed = [d for d in dues if d["payment_status"] == "claimed"]
    issues = safety.open_issues(conn, seller_id)
    promises = rows(conn.execute(
        "SELECT id, text FROM events WHERE seller_id=? AND kind='promise' AND read_back=0 ORDER BY id",
        (seller_id,)))
    held = rows(conn.execute(
        "SELECT b.code, p.name AS product FROM batches b JOIN products p ON p.id=b.product_id "
        "WHERE p.seller_id=? AND b.status='hold'", (seller_id,)))

    say: list[str] = []
    urgent = [i for i in issues if i["severity"] == "urgent"]
    for i in urgent:
        say.append(f"Urgent first: issue {i['id']}, a customer complained of health trouble: "
                   f"{i['description']}. That batch is on hold. She must decide: release the batch "
                   "or withdraw it, and refund or resend.")
    cook = inventory.to_make(conn, seller_id)
    for c in cook:
        n = len(c["order_ids"].split(","))
        shop = ", ".join(f"{x['qty']:g} {x['unit']} {x['material']}" for x in c["shopping"])
        say.append(f"To make for orders already taken: {amount(c['qty'], c['unit'])} of {c['product']}, "
                   f"for {n} order{'s' if n > 1 else ''} ({c['customers']}), promised by {_d(c['due'])}."
                   + (f" Buy: {shop}." if shop else ""))
    if pack:
        due_today = [o for o in pack if o["due_date"] <= t.isoformat()]
        say.append(f"{len(pack)} order{'s' if len(pack) > 1 else ''} to pack"
                   + (f", {len(due_today)} due today" if due_today else "") + ".")
        for o in pack[:5]:
            say.append(f"Order {o['id']} for {o['customer']}: {o['items']}"
                       + (" (pickup)" if o["delivery_mode"] == "pickup" else " (delivery)") + ".")
        if len(pack) > 5:
            say.append(f"And {len(pack) - 5} more.")
    else:
        say.append("No orders to pack today.")

    for p in plans:
        if p["days_left"] is None:
            if p["available"] <= 0:
                say.append(f"{p['product']} is out of stock.")
            continue
        line = f"{p['product']}: {p['available']:g} {p['unit']} left, enough for about {p['days_left']:g} days."
        if p["make_by"]:
            shop = ", ".join(f"{x['qty']:g} {x['unit']} {x['material']}" for x in p["shopping"])
            line += (f" Make a new batch of about {p['make_qty']:g} {p['unit']} by {_d(p['make_by'])}."
                     + (f" Buy: {shop}." if shop else ""))
        say.append(line)
    for b in expiring:
        say.append(f"Batch {b['code']} of {b['product']}, {b['qty_left']:g} {b['unit']}, "
                   f"expires on {_d(b['best_before'])}. It is being sold first.")
    if held and not urgent:
        say.append("On hold: " + ", ".join(f"{h['product']} batch {h['code']}" for h in held) + ".")

    say.append(f"Yesterday {_rupees(yesterday)} came in. This week {_rupees(week)}.")
    since = (t - timedelta(days=1)).isoformat()
    fb = rows(conn.execute("SELECT text FROM events WHERE seller_id=? AND kind='feedback' AND created_at>=? "
                           "ORDER BY id", (seller_id, since)))
    if fb:
        loved = sum("loved it" in f["text"] for f in fb)
        say.append(f"Customer feedback: {len(fb)} customer{'s' if len(fb) > 1 else ''} rated their order"
                   + (f", {loved} loved it" if loved else "") + ". " + " ".join(f["text"] for f in fb[-3:]))
    if dues:
        total_due = sum(d["total"] for d in dues)
        say.append(f"{len(dues)} payment{'s' if len(dues) > 1 else ''} pending, {_rupees(total_due)} in all.")
    for d in claimed[:3]:
        say.append(f"{d['customer']} says order {d['id']} is paid, {_rupees(d['total'])}. "
                   "Ask her to check her UPI and confirm.")

    for i in [i for i in issues if i["severity"] != "urgent"][:4]:
        if i["type"] == "bulk_approval":
            say.append(f"Issue {i['id']}: {i['customer'] or 'a customer'} wants a big order. "
                       f"{i['description']}. Approve or reject?")
        elif i["type"] == "refund_due":
            say.append(f"Issue {i['id']}: {i['description']}")
        else:
            say.append(f"Issue {i['id']}: {i['customer'] or 'a customer'} complained: "
                       f"{i['description']}. Refund, resend, or reject?")

    if promises:
        say.append(f"Since the last call Didi made {len(promises)} promise"
                   f"{'s' if len(promises) > 1 else ''} in her name: "
                   + " ".join(p["text"] for p in promises[-4:]))
        if mark_read:
            conn.execute(f"UPDATE events SET read_back=1 WHERE id IN ({','.join('?' * len(promises))})",
                         [p["id"] for p in promises])
    if orders.is_paused(s):
        say.append(f"New orders are paused until {_d(s['paused_until'])}.")
    if not s["fssai_number"]:
        say.append("Reminder: her food licence number (F S S A I) is not added yet. It is needed to sell legally.")

    short = _short(urgent, pack, t, plans, claimed, issues, s, cook)
    return {"seller": s["name"], "date": t.isoformat(), "say": " ".join(say), "short": short,
            "to_pack": pack, "stock": plans, "expiring": expiring, "earnings_yesterday": yesterday,
            "earnings_week": week, "pending_payments": dues, "issues": issues,
            "promises_read_back": len(promises)}


def _short(urgent, pack, t, plans, claimed, issues, s, cook=()) -> str:
    """At most three sentences, most urgent first: what the app says before 'read more'."""
    top: list[str] = []
    if urgent:
        top.append(f"Urgent: a customer reported health trouble ({urgent[0]['description'].rstrip('.')}). "
                   "Please decide on it first.")
    if cook:
        c = cook[0]
        top.append(f"Make {c['qty']:g} {c['unit']} {c['product']} for orders already taken, by {_d(c['due'])}.")
    if pack:
        due = sum(1 for o in pack if o["due_date"] <= t.isoformat())
        top.append(f"{len(pack)} order{'s' if len(pack) > 1 else ''} to pack"
                   + (f", {due} due today." if due else "."))
    out = [p for p in plans if p["days_left"] is None and p["available"] <= 0]
    soon = sorted((p for p in plans if p["make_by"]), key=lambda p: p["make_by"])
    if out:
        top.append(f"{out[0]['product']} is out of stock.")
    elif soon:
        p = soon[0]
        top.append(f"Make about {p['make_qty']:g} {p['unit']} {p['product']} by {_d(p['make_by'])}.")
    if claimed:
        top.append(f"{len(claimed)} customer{'s say they' if len(claimed) > 1 else ' says they'} paid: check your UPI.")
    others = [i for i in issues if i["severity"] != "urgent"]
    if others:
        top.append(f"{len(others)} complaint{'s' if len(others) > 1 else ''} or request{'s' if len(others) > 1 else ''} waiting for you.")
    if not top:
        top.append("Nothing urgent today." + ("" if s["fssai_number"] else " Add your FSSAI number when you can."))
    return " ".join(top[:3])


def answer(conn, seller_id: str, topic: str, product_name: str | None = None) -> dict:
    """Short answers to her questions during a call."""
    t = today()
    if topic == "earnings_today":
        v = orders.earnings(conn, seller_id, t, t)
        return {"value": v, "say": f"Today {_rupees(v)} has come in so far."}
    if topic == "earnings_week":
        v = orders.earnings(conn, seller_id, t - timedelta(days=6), t)
        return {"value": v, "say": f"In the last 7 days {_rupees(v)} came in."}
    if topic == "earnings_month":
        v = orders.earnings(conn, seller_id, t.replace(day=1), t)
        return {"value": v, "say": f"This month {_rupees(v)} came in so far."}
    if topic == "pending_payments":
        dues = orders.pending_payments(conn, seller_id)
        if not dues:
            return {"value": 0, "say": "Nobody owes her money right now."}
        names = ", ".join(f"{d['customer']} {_rupees(d['total'])}" for d in dues[:5])
        return {"value": sum(d["total"] for d in dues),
                "say": f"{len(dues)} pending: {names}."}
    if topic == "stock":
        prods = ([inventory.find_product(conn, seller_id, product_name)] if product_name
                 else inventory.products(conn, seller_id))
        parts = []
        for p in prods:
            plan = inventory.stock_plan(conn, p)
            part = f"{p['name']} {plan['available']:g} {p['unit']}"
            if plan["days_left"] is not None:
                part += f" (about {plan['days_left']:g} days)"
            parts.append(part)
        return {"say": "Stock: " + "; ".join(parts) + "."}
    if topic == "orders_today":
        pack = orders.to_pack(conn, seller_id, by=t)
        new = conn.execute("SELECT COUNT(*) FROM orders WHERE seller_id=? AND substr(created_at,1,10)=? "
                           "AND status!='cancelled'", (seller_id, t.isoformat())).fetchone()[0]
        return {"say": f"{new} new orders today. {len(pack)} due to be packed today."}
    if topic == "top_products":
        top = rows(conn.execute(
            "SELECT p.name, SUM(i.line_total) AS amt FROM order_items i JOIN skus s ON s.id=i.sku_id "
            "JOIN products p ON p.id=s.product_id JOIN orders o ON o.id=i.order_id WHERE o.seller_id=? "
            "AND o.status!='cancelled' AND o.created_at>=? GROUP BY p.id ORDER BY amt DESC LIMIT 3",
            (seller_id, (t - timedelta(days=30)).isoformat())))
        if not top:
            return {"say": "No sales in the last 30 days yet."}
        return {"say": "Best sellers this month: " +
                ", ".join(f"{r['name']} {_rupees(r['amt'])}" for r in top) + "."}
    if topic == "issues":
        iss = safety.open_issues(conn, seller_id)
        if not iss:
            return {"say": "No open issues."}
        return {"say": " ".join(f"Issue {i['id']}: {i['description']}." for i in iss[:4])}
    return {"say": "Didi can answer about earnings, pending payments, stock, today's orders, "
                   "best sellers and open issues."}


def due_for_call(conn, now_hhmm: str) -> list[dict]:
    """Sellers whose briefing time has come and who have not had a briefing call today.
    A shop that signed up today gets its first briefing tomorrow (its setup call is today), and no
    briefing is placed within 15 minutes of any other call to her: two calls at once ring busy."""
    t = today().isoformat()
    recent = (now() - timedelta(minutes=15)).isoformat(timespec="seconds")
    return rows(conn.execute(
        "SELECT * FROM sellers s WHERE s.phone NOT LIKE 'old:%' AND s.call_time<=? "
        "AND substr(s.created_at,1,10)<? "
        "AND NOT EXISTS (SELECT 1 FROM calls c WHERE c.seller_id=s.id AND c.kind='briefing' "
        "                AND substr(c.created_at,1,10)=?) "
        "AND NOT EXISTS (SELECT 1 FROM calls c WHERE c.seller_id=s.id AND c.created_at>=?)",
        (now_hhmm, t, t, recent)))

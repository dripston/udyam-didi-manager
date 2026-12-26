"""The game layer: XP, levels, the diya streak, badges and today's quests.

Everything is computed from tables the business already fills (orders, batches, calls,
issues, events), so the game needs no extra data entry and cannot be farmed by tapping.
Levels come from real business numbers, not from XP.
Health complaints never give a celebration: deciding one gives the same quiet XP whatever she decides.
"""
from datetime import date, datetime, timedelta

from ..db import rows, today
from . import inventory, orders, safety

XP = {"call": 10, "packed": 5, "delivered": 5, "batch": 15, "paid": 5, "decided": 20, "repeat": 10, "stock": 5}

LEVELS = [
    {"level": 1, "key": "ghar", "name": "Ghar ki Rasoi", "needs": {}},
    {"level": 2, "key": "pehla_grahak", "name": "Pehla Grahak", "needs": {"delivered": 5}},
    {"level": 3, "key": "thela", "name": "Mohalla ka Thela", "needs": {"delivered": 25, "repeat": 5}},
    {"level": 4, "key": "pehchaan", "name": "Gaon ki Pehchaan", "needs": {"delivered": 75, "earned": 10000}},
    {"level": 5, "key": "brand", "name": "Apna Brand", "needs": {"delivered": 150, "fssai": 1}},
]
STAGE = {1: 1, 2: 1, 3: 2, 4: 2, 5: 3}          # which shop scene each level shows
ANSWERED = ("connected", "completed", "done", "answered")


def stats(conn, sid: str) -> dict:
    one = lambda q, *a: conn.execute(q, (sid, *a)).fetchone()[0] or 0
    per_customer = [r[0] for r in conn.execute(
        "SELECT COUNT(*) FROM orders WHERE seller_id=? AND status!='cancelled' AND replacement_of IS NULL "
        "GROUP BY customer_id", (sid,))]
    s = orders.seller(conn, sid)
    return {
        "delivered": one("SELECT COUNT(*) FROM orders WHERE seller_id=? AND status='delivered' "
                         "AND replacement_of IS NULL"),
        "packed": one("SELECT COUNT(*) FROM orders WHERE seller_id=? AND status IN ('packed','delivered')"),
        "repeat": sum(1 for n in per_customer if n >= 2),
        "repeat_orders": sum(n - 1 for n in per_customer if n >= 2),
        "earned": orders.earnings(conn, sid, date(2000, 1, 1), today()),
        "fssai": 1 if s.get("fssai_number") else 0,
        "batches": one("SELECT COUNT(*) FROM batches b JOIN products p ON p.id=b.product_id WHERE p.seller_id=?"),
        "paid": one("SELECT COUNT(*) FROM orders WHERE seller_id=? AND payment_status='paid' AND paid_at IS NOT NULL"),
        "decided": one("SELECT COUNT(*) FROM issues WHERE seller_id=? AND status='resolved'"),
        "calls": one(f"SELECT COUNT(*) FROM calls WHERE seller_id=? AND status IN ({','.join('?' * len(ANSWERED))})",
                     *ANSWERED),
        "stock": one("SELECT COUNT(*) FROM events WHERE seller_id=? AND kind='stock'"),
    }


def xp_total(st: dict) -> int:
    return (XP["call"] * st["calls"] + XP["packed"] * st["packed"] + XP["delivered"] * st["delivered"]
            + XP["batch"] * st["batches"] + XP["paid"] * st["paid"] + XP["decided"] * st["decided"]
            + XP["repeat"] * st["repeat_orders"] + XP["stock"] * st["stock"])


def level_of(st: dict) -> dict:
    current = LEVELS[0]
    for lv in LEVELS[1:]:
        if all(st.get(k, 0) >= v for k, v in lv["needs"].items()):
            current = lv
        else:
            break
    nxt = next((lv for lv in LEVELS if lv["level"] == current["level"] + 1), None)
    needs, progress = [], 1.0
    if nxt:
        needs = [{"key": k, "have": min(st.get(k, 0), v), "need": v} for k, v in nxt["needs"].items()]
        progress = sum(n["have"] / n["need"] for n in needs) / len(needs)
    return {"level": current["level"], "key": current["key"], "name": current["name"],
            "stage": STAGE[current["level"]], "next": nxt and {**nxt, "needs": needs},
            "progress": round(progress, 3)}


def streak(conn, sid: str) -> list[dict]:
    """One diya per day for the last 7 days: lit if she answered a Didi call that day."""
    t = today()
    days = {r[0] for r in conn.execute(
        f"SELECT DISTINCT substr(created_at,1,10) FROM calls WHERE seller_id=? AND status IN "
        f"({','.join('?' * len(ANSWERED))})", (sid, *ANSWERED))}
    return [{"date": (t - timedelta(days=i)).isoformat(), "lit": (t - timedelta(days=i)).isoformat() in days}
            for i in range(6, -1, -1)]


def badges(conn, sid: str, st: dict) -> list[dict]:
    fast_safety = False
    for i in rows(conn.execute("SELECT created_at, resolved_at FROM issues WHERE seller_id=? AND type='health' "
                               "AND status='resolved' AND resolved_at IS NOT NULL", (sid,))):
        if datetime.fromisoformat(i["resolved_at"]) - datetime.fromisoformat(i["created_at"]) <= timedelta(days=1):
            fast_safety = True
    return [
        {"key": "pehla_batch", "earned": st["batches"] >= 1, "have": min(st["batches"], 1), "need": 1},
        {"key": "pehla_grahak", "earned": st["delivered"] >= 1, "have": min(st["delivered"], 1), "need": 1},
        {"key": "rs_1000", "earned": st["earned"] >= 1000, "have": min(int(st["earned"]), 1000), "need": 1000},
        {"key": "safety_first", "earned": fast_safety, "have": int(fast_safety), "need": 1},
        {"key": "fssai", "earned": bool(st["fssai"]), "have": st["fssai"], "need": 1},
        {"key": "diye_30", "earned": st["calls"] >= 30, "have": min(st["calls"], 30), "need": 30},
    ]


def quests(conn, sid: str) -> list[dict]:
    """Today's work, the same items the morning call reads out. Finished ones stay, ticked."""
    t = today()
    tomorrow = (t + timedelta(days=1)).isoformat()
    ts = t.isoformat()
    out = []
    for o in orders.to_pack(conn, sid, by=t + timedelta(days=1)):
        out.append({"kind": "pack", "id": o["id"], "customer": o["customer"], "items": o.get("items", []),
                    "due": o["due_date"], "delivery_mode": o["delivery_mode"], "xp": XP["packed"], "done": False})
    for o in rows(conn.execute(
            "SELECT o.id, o.due_date, o.delivery_mode, c.name AS customer FROM orders o JOIN customers c "
            "ON c.id=o.customer_id WHERE o.seller_id=? AND o.status='packed' AND o.due_date<=? ORDER BY o.due_date",
            (sid, tomorrow))):
        out.append({"kind": "deliver", "id": o["id"], "customer": o["customer"], "due": o["due_date"],
                    "delivery_mode": o["delivery_mode"], "xp": XP["delivered"], "done": False})
    for p in inventory.products(conn, sid):
        plan = inventory.stock_plan(conn, p)
        if plan["make_by"] and plan["make_by"] <= (t + timedelta(days=2)).isoformat():
            out.append({"kind": "batch", "product": p["name"], "qty": plan["make_qty"], "unit": p["unit"],
                        "make_by": plan["make_by"], "shopping": plan["shopping"], "xp": XP["batch"], "done": False})
    for d in orders.pending_payments(conn, sid):
        if d["payment_status"] == "claimed":
            out.append({"kind": "payment", "id": d["id"], "customer": d["customer"], "total": d["total"],
                        "xp": XP["paid"], "done": False})
    for i in safety.open_issues(conn, sid):
        if i["type"] != "health":                   # health issues get the urgent card, not a quest
            out.append({"kind": "issue", "id": i["id"], "type": i["type"], "customer": i["customer"],
                        "text": i["description"], "xp": XP["decided"], "done": False})
    # finished today, shown ticked so the board fills up as she works
    for o in rows(conn.execute(
            "SELECT o.id, o.status, c.name AS customer FROM orders o JOIN customers c ON c.id=o.customer_id "
            "WHERE o.seller_id=? AND o.status IN ('packed','delivered') AND substr(o.updated_at,1,10)=?", (sid, ts))):
        out.append({"kind": "pack" if o["status"] == "packed" else "deliver", "id": o["id"],
                    "customer": o["customer"], "xp": XP["packed"], "done": True})
    for b in rows(conn.execute(
            "SELECT b.code, b.qty_made, p.name AS product, p.unit FROM batches b JOIN products p ON p.id=b.product_id "
            "WHERE p.seller_id=? AND b.made_on=?", (sid, ts))):
        out.append({"kind": "batch", "product": b["product"], "qty": b["qty_made"], "unit": b["unit"],
                    "code": b["code"], "xp": XP["batch"], "done": True})
    for o in rows(conn.execute(
            "SELECT o.id, o.total, c.name AS customer FROM orders o JOIN customers c ON c.id=o.customer_id "
            "WHERE o.seller_id=? AND payment_status='paid' AND substr(paid_at,1,10)=?", (sid, ts))):
        out.append({"kind": "payment", "id": o["id"], "customer": o["customer"], "total": o["total"],
                    "xp": XP["paid"], "done": True})
    return out


def game_state(conn, sid: str) -> dict:
    st = stats(conn, sid)
    return {"xp": xp_total(st), "xp_rules": XP, **level_of(st), "levels": LEVELS,
            "streak": streak(conn, sid), "badges": badges(conn, sid, st), "quests": quests(conn, sid),
            "stats": st}

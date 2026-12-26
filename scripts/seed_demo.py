"""Create a demo business with two weeks of history.

    uv run python -m scripts.seed_demo --reset [--phone +91XXXXXXXXXX]

The phone is the seller's: morning calls go to it. Use your own number when testing.
"""
import argparse
import random
from datetime import timedelta

from app import config, db
from app.db import now, now_iso, tx
from app.services import inventory, orders

PRODUCTS = [
    # name, aliases, shelf days, max batch, reorder days, ingredients, allergens, skus, recipe
    ("Mango Pickle", "aam ka achar,aam achar,mango achar,aam ka achaar,kairi achar", 180, 10, 25,
     "Raw mango, mustard oil, salt, red chilli, fenugreek, fennel, turmeric, asafoetida",
     "Mustard",
     [("250g", 0.25, 90, 85), ("500g", 0.5, 170, 160), ("1kg", 1.0, 320, 300)],
     [("raw mango", 1.1, "kg", 60), ("mustard oil", 0.3, "litre", 180), ("spices", 0.15, "kg", 250)]),
    ("Lemon Pickle", "nimbu ka achar,nimbu achar,lime pickle,nimbu", 240, 6, 30,
     "Lemon, salt, red chilli, turmeric, mustard oil", "Mustard",
     [("250g", 0.25, 80, 75), ("500g", 0.5, 150, 140)],
     [("lemon", 1.2, "kg", 80), ("mustard oil", 0.2, "litre", 180), ("spices", 0.1, "kg", 250)]),
    ("Moong Dal Papad", "papad,papadam,moong papad,papad packet", 120, 5, 20,
     "Moong dal flour, salt, black pepper, cumin, oil", "None known; made in a kitchen that uses mustard",
     [("200g", 0.2, 60, 55)],
     [("moong dal", 1.0, "kg", 130), ("spices", 0.05, "kg", 250)]),
    ("Garam Masala", "masala,garam masala powder", 180, 3, 45,
     "Coriander, cumin, black pepper, cardamom, cinnamon, clove, bay leaf", "None known",
     [("100g", 0.1, 70, 65)],
     [("whole spices", 1.05, "kg", 600)]),
]

CUSTOMERS = [("Meena", "+919800000001"), ("Asha", "+919800000002"), ("Kavita", "+919800000003"),
             ("Sunita", "+919800000004"), ("Rekha", "+919800000005"), ("Pooja", "+919800000006"),
             ("Farida", "+919800000007"), ("Geeta", "+919800000008")]


def seed(phone: str, reset: bool) -> None:
    if reset and config.DB_PATH.exists():
        config.DB_PATH.unlink()
        for ext in ("-wal", "-shm"):
            p = config.DB_PATH.with_name(config.DB_PATH.name + ext)
            if p.exists():
                p.unlink()
    db.init()
    random.seed(7)
    t = now()
    with tx() as conn:
        conn.execute(
            "INSERT INTO sellers (id, name, phone, language, village, upi_id, fssai_number, call_time, "
            "delivery_note, delivery_fee, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("lakshmi", "Lakshmi", orders.normalize_phone(phone), "Hindi", "Rampur village, Barabanki, Uttar Pradesh",
             "lakshmi.achar@upi", "22726123000123", "08:00",
             "Pickup from her home in Rampur, or home delivery in Rampur and nearby villages for Rs 20",
             20, now_iso()))
        for name, aliases, shelf, maxb, reorder, ingr, allergens, skus, recipe in PRODUCTS:
            cur = conn.execute(
                "INSERT INTO products (seller_id, name, aliases, shelf_life_days, max_batch_qty, reorder_days, "
                "ingredients, allergens) VALUES (?,?,?,?,?,?,?,?)",
                ("lakshmi", name, aliases, shelf, maxb, reorder, ingr, allergens))
            pid = cur.lastrowid
            for label, qty, price, minp in skus:
                conn.execute("INSERT INTO skus (product_id, label, qty, price, min_price) VALUES (?,?,?,?,?)",
                             (pid, label, qty, price, minp))
            for mat, q, unit, cost in recipe:
                conn.execute("INSERT INTO recipes (product_id, material, qty_per_unit, unit, cost_per_unit) "
                             "VALUES (?,?,?,?,?)", (pid, mat, q, unit, cost))

        today = t.date()
        for product, qty, days_ago in [("Mango Pickle", 8, 40), ("Mango Pickle", 6, 12), ("Lemon Pickle", 5, 60),
                                       ("Moong Dal Papad", 4, 25), ("Garam Masala", 1.5, 30)]:
            inventory.add_batch(conn, "lakshmi", product, qty, today - timedelta(days=days_ago))

        custs = [orders.get_or_create_customer(conn, "lakshmi", ph, n) for n, ph in CUSTOMERS]
        sku_ids = {(r["name"], r["label"]): r["id"] for r in db.rows(conn.execute(
            "SELECT s.id, s.label, p.name FROM skus s JOIN products p ON p.id=s.product_id"))}

        def order(cust, items, days_ago, status="delivered", paid=True):
            r = orders.create_order(conn, "lakshmi", cust["id"],
                                    [{"sku_id": sku_ids[k], "packs": n} for k, n in items], "pickup",
                                    skip_approval=True)
            ts = (t - timedelta(days=days_ago, hours=random.randint(1, 8))).isoformat(timespec="seconds")
            due = (today - timedelta(days=days_ago - 1)).isoformat()
            conn.execute("UPDATE orders SET created_at=?, updated_at=?, due_date=?, status=?, payment_status=?, "
                         "paid_at=? WHERE id=?",
                         (ts, ts, due, status, "paid" if paid else "unpaid", ts if paid else None, r["order_id"]))
            return r["order_id"]

        # Two weeks of delivered, paid history (gives a selling rate for planning).
        menu = [("Mango Pickle", "500g"), ("Mango Pickle", "250g"), ("Mango Pickle", "1kg"),
                ("Lemon Pickle", "250g"), ("Moong Dal Papad", "200g"), ("Moong Dal Papad", "200g"),
                ("Garam Masala", "100g")]
        for d in range(14, 1, -1):
            for _ in range(random.randint(1, 2)):
                order(random.choice(custs), [(random.choice(menu), random.randint(1, 2))], d)
        # Old enough for a reorder reminder.
        order(custs[7], [(("Lemon Pickle", "250g"), 1)], 35)
        # Unpaid for 5 days (payment reminder), and one the customer says is paid.
        order(custs[4], [(("Lemon Pickle", "500g"), 1)], 5, paid=False)
        oid = order(custs[5], [(("Mango Pickle", "250g"), 2)], 1)
        conn.execute("UPDATE orders SET payment_status='claimed', paid_at=NULL WHERE id=?", (oid,))
        # Yesterday's paid sales.
        order(custs[1], [(("Mango Pickle", "1kg"), 1)], 1)
        # Open orders to pack today.
        for cust, items in [(custs[0], [(("Mango Pickle", "500g"), 2)]),
                            (custs[2], [(("Moong Dal Papad", "200g"), 3), (("Garam Masala", "100g"), 1)])]:
            r = orders.create_order(conn, "lakshmi", cust["id"],
                                    [{"sku_id": sku_ids[k], "packs": n} for k, n in items], "pickup")
            conn.execute("UPDATE orders SET due_date=? WHERE id=?", (today.isoformat(), r["order_id"]))
        # A complaint waiting for her decision.
        papad_order = order(custs[3], [(("Moong Dal Papad", "200g"), 2)], 3)
        conn.execute("INSERT INTO issues (seller_id, type, order_id, customer_id, description, created_at) "
                     "VALUES (?,?,?,?,?,?)", ("lakshmi", "complaint", papad_order, custs[3]["id"],
                                              "Papad packet arrived broken into pieces", now_iso()))
    print(f"Seeded demo seller 'lakshmi' (phone {orders.normalize_phone(phone)}) at {config.DB_PATH}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--phone", default="+919000000000")
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    seed(a.phone, a.reset)

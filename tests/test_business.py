from datetime import timedelta

import pytest

from app.db import row, rows, today, tx
from app.services import (BusinessRuleError, NeedsSellerApproval, briefing, inventory, orders,
                          reminders, safety)


def sku_id(conn, product, label):
    return row(conn.execute("SELECT s.id FROM skus s JOIN products p ON p.id=s.product_id "
                            "WHERE p.name=? AND s.label=?", (product, label)))["id"]


def cust(conn, sid, name="Meena"):
    return orders.find_customer(conn, sid, name)


# ---------- pricing limits ----------

def test_no_discount_on_small_orders(seeded):
    with tx() as conn:
        s = orders.seller(conn, seeded)
        sk = inventory.sku(conn, sku_id(conn, "Mango Pickle", "500g"))
        q = orders.quote_price(s, sk, 1, offered_unit_price=120)
        assert not q["accepted"] and q["unit_price"] == 170


def test_bulk_discount_capped_by_floor_and_percent(seeded):
    with tx() as conn:
        s = orders.seller(conn, seeded)
        sk = inventory.sku(conn, sku_id(conn, "Mango Pickle", "500g"))
        ok = orders.quote_price(s, sk, 6, offered_unit_price=162)
        assert ok["accepted"] and ok["unit_price"] == 162
        low = orders.quote_price(s, sk, 6, offered_unit_price=100)
        assert not low["accepted"] and low["unit_price"] >= sk["min_price"]


def test_order_rejects_price_below_minimum(seeded):
    with tx() as conn:
        c = cust(conn, seeded)
        with pytest.raises(BusinessRuleError):
            orders.create_order(conn, seeded, c["id"],
                                [{"sku_id": sku_id(conn, "Mango Pickle", "250g"), "packs": 1, "unit_price": 10}])


# ---------- stock limits ----------

def test_order_beyond_stock_is_made_to_order_within_reason(seeded):
    with tx() as conn:
        c = cust(conn, seeded)
        sk = inventory.sku(conn, sku_id(conn, "Garam Masala", "100g"))
        have = inventory.packs_available(conn, sk)
        o = orders.create_order(conn, seeded, c["id"], [{"sku_id": sk["id"], "packs": have + 1}], skip_approval=True)
        assert o["made_to_order"] and o["due_date"] == (today() + timedelta(days=2)).isoformat()
        cook = inventory.to_make(conn, seeded)
        assert [(t["product"], t["qty"]) for t in cook] == [("Garam Masala", 0.1)]
        with pytest.raises(BusinessRuleError, match="in stock"):     # far more than she can ever make at once
            orders.create_order(conn, seeded, cust(conn, seeded, "Ravi")["id"],
                                [{"sku_id": sk["id"], "packs": 1000}], skip_approval=True)


def test_demo_flow_batch_order_cook_call(seeded, monkeypatch):
    """She reports a batch; a customer orders more than that; Didi works out what to cook and calls her;
    her next batch fills the waiting order."""
    from app.services import production, sarvam_calls
    placed = []
    monkeypatch.setattr(sarvam_calls, "place_call", lambda conn, s, kind, reason="", note="": placed.append((kind, reason, note)) or {"status": "queued"})
    with tx() as conn:
        mango = inventory.find_product(conn, seeded, "Mango Pickle")
        inventory.correct_stock(conn, seeded, "Mango Pickle", 0)
        inventory.add_batch(conn, seeded, "Mango Pickle", 2)                  # "I made 2 kg mango pickle"
        sk = inventory.sku(conn, sku_id(conn, "Mango Pickle", "250g"))
        o = orders.create_order(conn, seeded, cust(conn, seeded)["id"],     # 3 kg wanted, 2 kg made
                                [{"sku_id": sk["id"], "packs": 12}], channel="telegram", skip_approval=True)
        assert o["made_to_order"]
        assert [(t["product"], t["qty"]) for t in inventory.to_make(conn, seeded)] == [("Mango Pickle", 1.0)]
        assert "To make for orders already taken: 1 kg of Mango Pickle" in str(briefing.compose(conn, seeded)["say"])
    production.call_if_needed(seeded)
    assert placed and placed[0][0] == "production" and "1 kg Mango Pickle" in placed[0][1]
    assert placed[0][2].startswith("Make 1 kg of Mango Pickle for 1 order (Meena), promised by")
    with tx() as conn:
        b = inventory.add_batch(conn, seeded, "Mango Pickle", 1.5)          # she cooks it
        assert b["filled_orders"] == [o["order_id"]]
        assert inventory.to_make(conn, seeded) == []
        assert abs(inventory.available_qty(conn, mango["id"]) - 0.5) < 1e-9


def test_fifo_takes_oldest_batch_first(seeded):
    with tx() as conn:
        c = cust(conn, seeded)
        r = orders.create_order(conn, seeded, c["id"],
                                [{"sku_id": sku_id(conn, "Mango Pickle", "250g"), "packs": 1}])
        used = safety.batches_in_order(conn, r["order_id"])
        oldest = row(conn.execute(
            "SELECT b.code FROM batches b JOIN products p ON p.id=b.product_id WHERE p.name='Mango Pickle' "
            "AND b.qty_left>0 ORDER BY b.best_before LIMIT 1"))["code"]
        assert used[0]["code"] == oldest


def test_cancel_returns_stock(seeded):
    with tx() as conn:
        c = cust(conn, seeded)
        sk = inventory.sku(conn, sku_id(conn, "Lemon Pickle", "250g"))
        before = inventory.available_qty(conn, sk["product_id"])
        r = orders.create_order(conn, seeded, c["id"], [{"sku_id": sk["id"], "packs": 2}])
        assert inventory.available_qty(conn, sk["product_id"]) == pytest.approx(before - 0.5)
        orders.update_order(conn, seeded, orders.get_order(conn, seeded, r["order_id"]), "cancel")
        assert inventory.available_qty(conn, sk["product_id"]) == pytest.approx(before)


def test_expired_batch_never_sold(seeded):
    with tx() as conn:
        b = row(conn.execute("SELECT b.* FROM batches b JOIN products p ON p.id=b.product_id "
                             "WHERE p.name='Garam Masala'"))
        conn.execute("UPDATE batches SET best_before=? WHERE id=?", (today().isoformat(), b["id"]))
        inventory.expire_batches(conn)
        assert inventory.available_qty(conn, b["product_id"]) == 0


def test_paused_seller_takes_no_orders(seeded):
    with tx() as conn:
        conn.execute("UPDATE sellers SET paused_until=? WHERE id=?",
                     ((today() + timedelta(days=2)).isoformat(), seeded))
        with pytest.raises(BusinessRuleError, match="not taking new orders"):
            orders.create_order(conn, seeded, cust(conn, seeded)["id"],
                                [{"sku_id": sku_id(conn, "Mango Pickle", "250g"), "packs": 1}])


def test_big_order_needs_her_approval_then_goes_through(seeded):
    with tx() as conn:
        c = cust(conn, seeded, "Asha")
        conn.execute("UPDATE sellers SET bulk_order_limit_packs=3 WHERE id=?", (seeded,))
    items = [{"sku_id": None, "packs": 4}]
    # The exception leaves the transaction exactly the way a real request does.
    with pytest.raises(NeedsSellerApproval) as e:
        with tx() as conn:
            items[0]["sku_id"] = sku_id(conn, "Mango Pickle", "250g")
            orders.create_order(conn, seeded, c["id"], items)
    with tx() as conn:
        issue = row(conn.execute("SELECT * FROM issues WHERE id=?", (e.value.issue_id,)))
        assert issue and issue["type"] == "bulk_approval"      # survived the refusal
        assert row(conn.execute("SELECT COUNT(*) AS n FROM orders WHERE customer_id=? AND created_at>=?",
                                (c["id"], today().isoformat())))["n"] == 0
        said = safety.resolve_issue(conn, seeded, e.value.issue_id, "approve")
        assert "approved" in said


# ---------- safety ----------

def test_health_complaint_holds_batch_and_warns_other_buyers(seeded):
    with tx() as conn:
        meena, asha = cust(conn, seeded, "Meena"), cust(conn, seeded, "Asha")
        sk = sku_id(conn, "Lemon Pickle", "250g")
        o1 = orders.create_order(conn, seeded, meena["id"], [{"sku_id": sk, "packs": 1}])
        orders.create_order(conn, seeded, asha["id"], [{"sku_id": sk, "packs": 1}])
        res = safety.report_complaint(conn, seeded, meena["id"], "My son had stomach pain after eating",
                                      o1["order_id"])
        assert res["health"] and res["held_batches"]
        held = row(conn.execute("SELECT status FROM batches WHERE code=?", (res["held_batches"][0],)))
        assert held["status"] == "hold"
        assert res["customers_warned"] >= 1
        recall = rows(conn.execute("SELECT * FROM messages WHERE customer_id=? AND kind='recall'", (asha["id"],)))
        assert recall
        call = row(conn.execute("SELECT * FROM calls WHERE kind='urgent' ORDER BY id DESC"))
        assert call and call["status"] == "pending"
        # Held stock cannot be sold.
        sk_row = inventory.sku(conn, sk)
        assert inventory.packs_available(conn, sk_row) == 0
        # Only she can release it, and the issue stays open until the customer is also handled.
        said = safety.resolve_issue(conn, seeded, res["issue_id"], "release_batch")
        assert inventory.packs_available(conn, sk_row) > 0
        assert "still needs" in said
        assert row(conn.execute("SELECT status FROM issues WHERE id=?", (res["issue_id"],)))["status"] == "open"
        safety.resolve_issue(conn, seeded, res["issue_id"], "refund")
        assert row(conn.execute("SELECT status FROM issues WHERE id=?", (res["issue_id"],)))["status"] == "resolved"


def test_customer_claim_is_not_payment(seeded):
    with tx() as conn:
        c = cust(conn, seeded)
        r = orders.create_order(conn, seeded, c["id"],
                                [{"sku_id": sku_id(conn, "Moong Dal Papad", "200g"), "packs": 1}])
        assert orders.claim_payment(conn, seeded, r["order_id"]) == "claimed"
        o = orders.get_order(conn, seeded, r["order_id"])
        assert o["payment_status"] == "claimed"
        assert r["upi_link"].startswith("upi://pay?pa=lakshmi.achar%40upi")


# ---------- planning & briefing ----------

def test_stock_plan_suggests_batch_and_shopping(seeded):
    with tx() as conn:
        p = inventory.find_product(conn, seeded, "papad")
        plan = inventory.stock_plan(conn, p)
        assert plan["rate_per_day"] > 0
        if plan["make_by"]:
            assert plan["make_qty"] <= p["max_batch_qty"]
            assert any(x["material"] == "moong dal" for x in plan["shopping"])


def test_briefing_reads_back_promises_once(seeded):
    with tx() as conn:
        b1 = briefing.compose(conn, seeded)
        assert "to pack" in b1["say"] and "Issue" in b1["say"]
        assert b1["promises_read_back"] >= 1
        b2 = briefing.compose(conn, seeded)
        assert b2["promises_read_back"] == 0


def test_product_name_matching_handles_hindi_aliases(seeded):
    with tx() as conn:
        assert inventory.find_product(conn, seeded, "aam ka achaar")["name"] == "Mango Pickle"
        assert inventory.find_product(conn, seeded, "nimbu")["name"] == "Lemon Pickle"
        with pytest.raises(BusinessRuleError):
            inventory.find_product(conn, seeded, "chocolate cake")


def test_reminders_sent_once(seeded):
    with tx() as conn:
        first = reminders.reorder_reminders(conn, seeded) + reminders.payment_reminders(conn, seeded)
        again = reminders.reorder_reminders(conn, seeded) + reminders.payment_reminders(conn, seeded)
        assert first >= 2 and again == 0


def test_perishable_products_refused(seeded):
    from app.services import listings
    with tx() as conn:
        with pytest.raises(BusinessRuleError, match="perishable"):
            listings.add_product(conn, seeded, "Rasgulla", "500g", 0.5, 200, 180, 3)

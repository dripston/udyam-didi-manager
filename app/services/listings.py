"""Marketplace listings (Meesho, e-Saras, ONDC apps) and pack labels.

Guardrail: no listing or label for a product unless her FSSAI number, ingredients and allergen
information exist, because selling packaged food without them is not legal or safe.
"""
from datetime import date, timedelta

from ..db import row
from . import BusinessRuleError, inventory, llm, orders

PLATFORMS = {"meesho": "Meesho (non-GST sellers can sell within their own state)",
             "esaras": "e-Saras, the government marketplace for SHG products",
             "ondc": "ONDC seller apps", "whatsapp": "a WhatsApp status / catalogue post"}


def _check(s: dict, p: dict) -> None:
    missing = [n for n, v in (("FSSAI registration number", s["fssai_number"]),
                              ("ingredients", p["ingredients"]),
                              ("allergen information", p["allergens"])) if not v]
    if missing:
        raise BusinessRuleError(f"Cannot list {p['name']} yet: missing {', '.join(missing)}.")


def label(conn, seller_id: str, product_name: str, batch_code: str | None = None) -> dict:
    """The facts every pack must carry."""
    s = orders.seller(conn, seller_id)
    p = inventory.find_product(conn, seller_id, product_name)
    _check(s, p)
    b = None
    if batch_code:
        b = row(conn.execute("SELECT * FROM batches WHERE code=? AND product_id=?",
                             (batch_code.upper(), p["id"])))
    if not b:
        b = row(conn.execute("SELECT * FROM batches WHERE product_id=? AND status='active' "
                             "ORDER BY made_on DESC LIMIT 1", (p["id"],)))
    made = date.fromisoformat(b["made_on"]) if b else date.today()
    best = date.fromisoformat(b["best_before"]) if b else made + timedelta(days=p["shelf_life_days"])
    return {"product": p["name"], "maker": s["name"], "address": s["village"],
            "fssai": s["fssai_number"], "ingredients": p["ingredients"],
            "allergens": p["allergens"], "batch": b["code"] if b else None,
            "made_on": made.isoformat(), "best_before": best.isoformat(),
            "packs": [{"label": k["label"], "mrp": k["price"]} for k in inventory.skus_for(conn, p["id"])],
            "storage": "Store in a cool, dry place. Use a dry spoon."}


def generate_listing(conn, seller_id: str, product_name: str, platform: str = "meesho",
                     language: str = "English") -> dict:
    s = orders.seller(conn, seller_id)
    p = inventory.find_product(conn, seller_id, product_name)
    _check(s, p)
    lab = label(conn, seller_id, p["name"])
    system = ("You write honest product listings for small home food businesses in India. "
              "Use only the facts given. Never invent health benefits, awards, certifications "
              "(other than the FSSAI number given), weights or prices. Return only JSON with keys: "
              "title (max 80 chars), bullets (list of 4 short points), description (max 120 words), "
              "search_keywords (list of 8), photo_tips (list of 3).")
    user = (f"Platform: {PLATFORMS.get(platform, platform)}. Language: {language}.\n"
            f"Product: {p['name']}. Made by {s['name']}, a home cook in {s['village']}.\n"
            f"Packs and prices: {', '.join(f'{x['label']} Rs {x['mrp']:g}' for x in lab['packs'])}.\n"
            f"Ingredients: {p['ingredients']}. Allergens: {p['allergens']}.\n"
            f"Shelf life: {p['shelf_life_days']} days. FSSAI: {s['fssai_number']}.")
    listing = llm.complete_json(system, user)
    return {"platform": platform, "listing": listing, "label": lab}


def add_product(conn, seller_id: str, name: str, pack_label: str, pack_qty: float, price: float,
                min_price: float | None, shelf_life_days: int, unit: str = "kg",
                ingredients: str | None = None, allergens: str | None = None,
                perishable: bool = False) -> dict:
    """Add a product or a new pack size during her setup call."""
    if price <= 0 or pack_qty <= 0:
        raise BusinessRuleError("Price and pack size must be more than zero.")
    min_price = min_price if min_price is not None else price
    if min_price > price:
        raise BusinessRuleError("The lowest price cannot be more than the normal price.")
    if perishable:
        raise BusinessRuleError("Cooked and perishable food is not supported yet. Only dry, "
                                "long-lasting items like pickles, papad and masalas for now.")
    if shelf_life_days < 7:
        raise BusinessRuleError("Items that last less than a week count as perishable and are not supported yet.")
    try:
        p = inventory.find_product(conn, seller_id, name)
    except BusinessRuleError:
        cur = conn.execute(
            "INSERT INTO products (seller_id, name, unit, shelf_life_days, ingredients, allergens) "
            "VALUES (?,?,?,?,?,?)", (seller_id, name.strip().title(), unit, shelf_life_days,
                                     ingredients, allergens))
        p = row(conn.execute("SELECT * FROM products WHERE id=?", (cur.lastrowid,)))
    existing = row(conn.execute("SELECT * FROM skus WHERE product_id=? AND lower(label)=lower(?)",
                                (p["id"], pack_label)))
    if existing:
        conn.execute("UPDATE skus SET price=?, min_price=?, qty=?, active=1 WHERE id=?",
                     (price, min_price, pack_qty, existing["id"]))
    else:
        conn.execute("INSERT INTO skus (product_id, label, qty, price, min_price) VALUES (?,?,?,?,?)",
                     (p["id"], pack_label, pack_qty, price, min_price))
    if ingredients or allergens:
        conn.execute("UPDATE products SET ingredients=COALESCE(?, ingredients), "
                     "allergens=COALESCE(?, allergens) WHERE id=?", (ingredients, allergens, p["id"]))
    return {"product": p["name"], "pack": pack_label, "price": price, "min_price": min_price}


def set_price(conn, seller_id: str, product_name: str, pack: str | None, price: float | None,
              min_price: float | None) -> dict:
    sk = inventory.find_sku(conn, seller_id, product_name, pack)
    new_price = price if price is not None else sk["price"]
    new_min = min_price if min_price is not None else min(sk["min_price"], new_price)
    if new_min > new_price:
        raise BusinessRuleError("The lowest price cannot be more than the normal price.")
    conn.execute("UPDATE skus SET price=?, min_price=? WHERE id=?", (new_price, new_min, sk["id"]))
    return {"product": sk["product_name"], "pack": sk["label"], "price": new_price, "min_price": new_min}

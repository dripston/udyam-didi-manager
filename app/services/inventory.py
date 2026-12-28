"""Products, batches and stock.

Stock lives in batches, measured in the product's unit (usually kg). A pack (SKU) takes
`sku.qty` units. Orders take stock from the batch that expires first (FIFO by best-before),
and every allocation is recorded, which is what makes batch recalls possible.
"""
import difflib
import re
import math
from datetime import date, timedelta

from .. import config
from ..db import log_event, now, now_iso, row, rows, today
from . import BusinessRuleError


# ---------- lookup ----------

def products(conn, seller_id: str, active_only: bool = True) -> list[dict]:
    q = "SELECT * FROM products WHERE seller_id=?" + (" AND active=1" if active_only else "")
    return rows(conn.execute(q + " ORDER BY id", (seller_id,)))


def skus_for(conn, product_id: int) -> list[dict]:
    return rows(conn.execute(
        "SELECT * FROM skus WHERE product_id=? AND active=1 ORDER BY qty", (product_id,)))


def sku(conn, sku_id: int) -> dict | None:
    return row(conn.execute(
        "SELECT s.*, p.name AS product_name, p.seller_id, p.unit FROM skus s "
        "JOIN products p ON p.id=s.product_id WHERE s.id=?", (sku_id,)))


def _norm(s: str) -> str:
    return " ".join((s or "").lower().replace("-", " ").split())


def find_product(conn, seller_id: str, name: str) -> dict:
    """Match a spoken or typed product name ('aam ka achaar', 'mango pickle') to a product."""
    want = _norm(name)
    best, best_score = None, 0.0
    for p in products(conn, seller_id):
        names = [p["name"]] + [a for a in p["aliases"].split(",") if a.strip()]
        for n in names:
            n = _norm(n)
            score = 1.0 if (want == n or want in n or n in want) else \
                difflib.SequenceMatcher(None, want, n).ratio()
            if score > best_score:
                best, best_score = p, score
    if not best or best_score < 0.6:
        known = ", ".join(p["name"] for p in products(conn, seller_id))
        raise BusinessRuleError(f"No product called '{name}'. Products are: {known}.")
    return best


def find_sku(conn, seller_id: str, product_name: str, pack: str | None) -> dict:
    p = find_product(conn, seller_id, product_name)
    options = skus_for(conn, p["id"])
    if not options:
        raise BusinessRuleError(f"{p['name']} has no pack sizes set.")
    if pack:
        want = _norm(pack).replace(" ", "")
        for s in options:
            if _norm(s["label"]).replace(" ", "") == want:
                return sku(conn, s["id"])
        labels = [s["label"] for s in options]
        close = difflib.get_close_matches(pack, labels, n=1, cutoff=0.5)
        if close:
            return sku(conn, next(s["id"] for s in options if s["label"] == close[0]))
        raise BusinessRuleError(f"{p['name']} comes in {', '.join(labels)}.")
    if len(options) == 1:
        return sku(conn, options[0]["id"])
    raise BusinessRuleError(
        f"Which pack of {p['name']}: {', '.join(s['label'] for s in options)}?")


# ---------- batches ----------

def batch_code(conn, product: dict, made_on: date) -> str:
    initials = "".join(w[0] for w in product["name"].upper().split())[:3]
    base = f"{initials}-{made_on:%d%m}"
    n = conn.execute("SELECT COUNT(*) FROM batches WHERE code LIKE ?", (base + "%",)).fetchone()[0]
    return base if n == 0 else f"{base}-{n + 1}"


def add_batch(conn, seller_id: str, product_name: str, qty: float,
              made_on: date | None = None) -> dict:
    if qty <= 0:
        raise BusinessRuleError("The batch quantity must be more than zero.")
    p = find_product(conn, seller_id, product_name)
    if qty > p["max_batch_qty"] * 3:
        raise BusinessRuleError(
            f"{qty:g} {p['unit']} is much more than her usual batch of {p['max_batch_qty']:g}. "
            "Confirm the quantity again.")
    made_on = made_on or today()
    if made_on > today():
        raise BusinessRuleError("A batch cannot be made in the future.")
    best_before = made_on + timedelta(days=p["shelf_life_days"])
    code = batch_code(conn, p, made_on)
    cur = conn.execute(
        "INSERT INTO batches (product_id, code, made_on, best_before, qty_made, qty_left, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (p["id"], code, made_on.isoformat(), best_before.isoformat(), qty, qty, now_iso()))
    log_event(conn, seller_id, "batch", f"New batch {code}: {qty:g} {p['unit']} of {p['name']}, "
                                        f"best before {best_before:%d %b}.")
    filled = fill_waiting(conn, p["id"])
    return {"id": cur.lastrowid, "code": code, "product": p["name"], "qty": qty,
            "unit": p["unit"], "best_before": best_before.isoformat(), "filled_orders": filled}


PACK_WORDS = re.compile(r"^(packs?|packets?|pkts?|jars?|bottles?|pouch(es)?|box(es)?|dabba|dabbe|pack[ae]t)$", re.I)
GRAM_WORDS = re.compile(r"^(g|gm|gms|grams?)$", re.I)


def main_pack(conn, product_id: int) -> dict | None:
    """The pack she sells most of this product in (her first active pack size)."""
    return row(conn.execute("SELECT * FROM skus WHERE product_id=? AND active=1 ORDER BY id", (product_id,)))


def to_product_units(conn, p: dict, qty: float, unit: str | None) -> float:
    """She may say '10 packets' or '2.5 kilo' or '500 grams'. Stock is kept in the product's unit."""
    u = (unit or "").strip().lower()
    if u and PACK_WORDS.match(u):
        pk = main_pack(conn, p["id"])
        if not pk:
            raise BusinessRuleError(f"{p['name']} has no pack size yet. Say the amount in {p['unit']}.")
        return round(qty * pk["qty"], 3)
    if u and GRAM_WORDS.match(u) and p["unit"] == "kg":
        return round(qty / 1000, 3)
    return qty


def in_packs(conn, product_id: int, qty: float) -> str:
    """'10 packs of 250g' for a quantity, so she hears it the way her customers order it."""
    pk = main_pack(conn, product_id)
    if not pk or pk["qty"] <= 0:
        return ""
    n = qty / pk["qty"]
    return f"{n:g} packs of {pk['label']}" if abs(n - round(n)) < 1e-6 else f"about {math.floor(n)} packs of {pk['label']}"


def recent_batch(conn, product_id: int, minutes: int = 10) -> dict | None:
    """The batch of this product recorded in the last few minutes, if nothing has been sold from it."""
    since = (now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    return row(conn.execute(
        "SELECT * FROM batches b WHERE product_id=? AND status='active' AND created_at>=? "
        "AND NOT EXISTS (SELECT 1 FROM allocations a WHERE a.batch_id=b.id) ORDER BY id DESC",
        (product_id, since)))


def correct_batch(conn, seller_id: str, product_name: str, qty: float) -> dict:
    """She says the amount just recorded was wrong: change that batch, don't add another."""
    p = find_product(conn, seller_id, product_name)
    b = recent_batch(conn, p["id"], minutes=60)
    if not b:
        raise BusinessRuleError(f"There is no {p['name']} batch recorded in the last hour to correct. "
                                "If she counted her stock, use the stock count instead.")
    if qty <= 0:
        raise BusinessRuleError("The batch quantity must be more than zero.")
    conn.execute("UPDATE batches SET qty_made=?, qty_left=? WHERE id=?", (qty, qty, b["id"]))
    log_event(conn, seller_id, "batch", f"Batch {b['code']} corrected from {b['qty_made']:g} to {qty:g} {p['unit']} "
                                        f"of {p['name']}.")
    filled = fill_waiting(conn, p["id"])
    return {"id": b["id"], "code": b["code"], "product": p["name"], "qty": qty, "before": b["qty_made"],
            "unit": p["unit"], "best_before": b["best_before"], "filled_orders": filled, "corrected": True}


def fill_waiting(conn, product_id: int) -> list[int]:
    """A fresh batch goes first to orders that were waiting for it, oldest order first.
    Returns the orders that now have everything they need."""
    waiting = rows(conn.execute(
        "SELECT i.id, i.order_id, i.to_make_qty FROM order_items i JOIN orders o ON o.id=i.order_id "
        "JOIN skus s ON s.id=i.sku_id WHERE s.product_id=? AND i.to_make_qty>0 "
        "AND o.status NOT IN ('cancelled','delivered') ORDER BY o.created_at, i.id", (product_id,)))
    touched = []
    for w in waiting:
        have = available_qty(conn, product_id)
        if have <= 1e-9:
            break
        take = round(min(have, w["to_make_qty"]), 3)
        allocate(conn, w["id"], product_id, take)
        conn.execute("UPDATE order_items SET to_make_qty=ROUND(to_make_qty-?,3) WHERE id=?", (take, w["id"]))
        touched.append(w["order_id"])
    return sorted({oid for oid in touched if not conn.execute(
        "SELECT 1 FROM order_items WHERE order_id=? AND to_make_qty>0", (oid,)).fetchone()})


def to_make(conn, seller_id: str) -> list[dict]:
    """What she must cook for orders already taken beyond her stock, earliest promise first."""
    out = rows(conn.execute(
        "SELECT p.id AS product_id, p.name AS product, p.unit, ROUND(SUM(i.to_make_qty),3) AS qty, "
        "MIN(o.due_date) AS due, GROUP_CONCAT(DISTINCT o.id) AS order_ids, "
        "GROUP_CONCAT(DISTINCT COALESCE(c.name, 'a customer')) AS customers "
        "FROM order_items i JOIN orders o ON o.id=i.order_id JOIN skus s ON s.id=i.sku_id "
        "JOIN products p ON p.id=s.product_id JOIN customers c ON c.id=o.customer_id "
        "WHERE o.seller_id=? AND i.to_make_qty>0 AND o.status NOT IN ('cancelled','delivered') "
        "GROUP BY p.id ORDER BY due, p.name", (seller_id,)))
    for t in out:
        t["shopping"] = shopping_list(conn, t["product_id"], t["qty"])
    return out


def sellable_batches(conn, product_id: int, on: date | None = None) -> list[dict]:
    """Active batches that still have enough shelf life to be sold, oldest expiry first."""
    on = on or today()
    cutoff = (on + timedelta(days=config.MIN_SHELF_DAYS_AT_SALE)).isoformat()
    return rows(conn.execute(
        "SELECT * FROM batches WHERE product_id=? AND status='active' AND qty_left>0 "
        "AND best_before>? ORDER BY best_before, id", (product_id, cutoff)))


def available_qty(conn, product_id: int) -> float:
    return round(sum(b["qty_left"] for b in sellable_batches(conn, product_id)), 3)


def packs_available(conn, sku_row: dict) -> int:
    return int(math.floor(available_qty(conn, sku_row["product_id"]) / sku_row["qty"] + 1e-9))


def allocate(conn, order_item_id: int, product_id: int, qty: float, allow_short: bool = False) -> list[dict]:
    """Take `qty` units from batches, earliest expiry first. Raises if stock is short,
    unless allow_short (made-to-order): then it takes what there is and the rest is cooked later."""
    batches = sellable_batches(conn, product_id)
    if not allow_short and sum(b["qty_left"] for b in batches) + 1e-9 < qty:
        raise BusinessRuleError("Not enough stock for that order.")
    taken, need = [], qty
    for b in batches:
        if need <= 1e-9:
            break
        take = min(b["qty_left"], need)
        conn.execute("UPDATE batches SET qty_left=ROUND(qty_left-?,3) WHERE id=?", (take, b["id"]))
        conn.execute("INSERT INTO allocations (order_item_id, batch_id, qty) VALUES (?,?,?)",
                     (order_item_id, b["id"], take))
        taken.append({"batch": b["code"], "qty": take})
        need -= take
    return taken


def release_order_stock(conn, order_id: int) -> None:
    """Return an order's stock to its batches (cancelled order). Held batches stay held."""
    allocs = rows(conn.execute(
        "SELECT a.* FROM allocations a JOIN order_items i ON i.id=a.order_item_id "
        "WHERE i.order_id=?", (order_id,)))
    for a in allocs:
        conn.execute("UPDATE batches SET qty_left=ROUND(qty_left+?,3) WHERE id=?",
                     (a["qty"], a["batch_id"]))
        conn.execute("DELETE FROM allocations WHERE id=?", (a["id"],))


def expire_batches(conn) -> list[dict]:
    """Mark batches past best-before as expired so they can never be sold."""
    expired = rows(conn.execute(
        "SELECT b.*, p.seller_id, p.name AS product_name FROM batches b "
        "JOIN products p ON p.id=b.product_id "
        "WHERE b.status='active' AND b.best_before<=?", (today().isoformat(),)))
    for b in expired:
        conn.execute("UPDATE batches SET status='expired' WHERE id=?", (b["id"],))
        if b["qty_left"] > 0:
            log_event(conn, b["seller_id"], "expired",
                      f"Batch {b['code']} of {b['product_name']} expired with "
                      f"{b['qty_left']:g} left. Do not sell it.")
    return expired


def correct_stock(conn, seller_id: str, product_name: str, actual_qty: float) -> dict:
    """She counts what is really left. Adjust the newest batches to match."""
    p = find_product(conn, seller_id, product_name)
    if actual_qty < 0:
        raise BusinessRuleError("Stock cannot be negative.")
    batches = rows(conn.execute(
        "SELECT * FROM batches WHERE product_id=? AND status='active' AND qty_left>0 "
        "ORDER BY best_before DESC", (p["id"],)))
    current = sum(b["qty_left"] for b in batches)
    diff = round(actual_qty - current, 3)
    if diff > 0:
        raise BusinessRuleError(
            f"That is {diff:g} {p['unit']} more than recorded. If she made a new batch, "
            "record it as a new batch so it gets its own date.")
    remove = -diff
    for b in batches:          # trim the newest first; older stock stays to be sold first
        if remove <= 1e-9:
            break
        take = min(b["qty_left"], remove)
        conn.execute("UPDATE batches SET qty_left=ROUND(qty_left-?,3) WHERE id=?", (take, b["id"]))
        remove -= take
    log_event(conn, seller_id, "stock", f"Stock of {p['name']} corrected to {actual_qty:g} {p['unit']}.")
    return {"product": p["name"], "before": round(current, 3), "after": actual_qty, "unit": p["unit"]}


# ---------- planning ----------

def sell_rate(conn, product_id: int, days: int = config.SELL_RATE_WINDOW_DAYS) -> float:
    """Average units sold per day over the recent window (cancelled orders excluded)."""
    since = (today() - timedelta(days=days)).isoformat()
    sold = conn.execute(
        "SELECT COALESCE(SUM(i.packs*s.qty),0) FROM order_items i "
        "JOIN skus s ON s.id=i.sku_id JOIN orders o ON o.id=i.order_id "
        "WHERE s.product_id=? AND o.status!='cancelled' AND o.replacement_of IS NULL "
        "AND o.created_at>=?", (product_id, since)).fetchone()[0]
    return round(sold / days, 3)


def stock_plan(conn, product: dict) -> dict:
    """How long stock lasts, and when and how much to make next."""
    avail = available_qty(conn, product["id"])
    rate = sell_rate(conn, product["id"])
    plan = {"product": product["name"], "unit": product["unit"], "available": avail,
            "rate_per_day": rate, "days_left": None, "make_by": None, "make_qty": None,
            "shopping": []}
    if rate <= 0:
        return plan
    days_left = avail / rate
    plan["days_left"] = round(days_left, 1)
    if days_left > config.LOW_STOCK_DAYS:
        return plan
    # Make enough to cover the target period, but never more than sells before best-before.
    cover = min(config.TARGET_COVER_DAYS, product["shelf_life_days"] * 0.7)
    qty = min(product["max_batch_qty"], rate * cover)
    qty = max(0.5, math.floor(qty * 2) / 2)
    lead = 2  # days to buy materials and prepare
    make_by = today() + timedelta(days=max(0, int(days_left) - lead))
    plan.update(make_by=make_by.isoformat(), make_qty=qty,
                shopping=shopping_list(conn, product["id"], qty))
    return plan


def shopping_list(conn, product_id: int, qty: float) -> list[dict]:
    items = rows(conn.execute("SELECT * FROM recipes WHERE product_id=?", (product_id,)))
    return [{"material": r["material"], "qty": round(r["qty_per_unit"] * qty, 2),
             "unit": r["unit"], "est_cost": round(r["cost_per_unit"] * r["qty_per_unit"] * qty)}
            for r in items]


def expiring_soon(conn, seller_id: str) -> list[dict]:
    until = (today() + timedelta(days=config.EXPIRY_WARNING_DAYS)).isoformat()
    return rows(conn.execute(
        "SELECT b.code, b.qty_left, b.best_before, p.name AS product, p.unit FROM batches b "
        "JOIN products p ON p.id=b.product_id WHERE p.seller_id=? AND b.status='active' "
        "AND b.qty_left>0 AND b.best_before<=? ORDER BY b.best_before", (seller_id, until)))


def catalogue(conn, seller_id: str) -> list[dict]:
    """What customers can buy right now, with live pack availability."""
    out = []
    for p in products(conn, seller_id):
        for s in skus_for(conn, p["id"]):
            s = sku(conn, s["id"])
            out.append({"sku_id": s["id"], "product": p["name"], "pack": s["label"],
                        "price": s["price"], "packs_available": packs_available(conn, s),
                        "ingredients": p["ingredients"], "allergens": p["allergens"]})
    return out

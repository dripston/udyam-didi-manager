"""Endpoints the Sarvam voice agent calls during a call with the seller.

Every response has `say`: plain English sentences the agent turns into speech in her language.
A broken limit is not an HTTP error: it comes back as ok=false with the reason in `say`,
so the agent can tell her what went wrong instead of going silent.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, field_validator

from .. import config
from ..db import log_event, now_iso, today, tx
from ..services import BusinessRuleError, NeedsSellerApproval, briefing, fssai, inventory, listings, orders, safety, schemes


def check_key(x_didi_key: str = Header(default="")):
    if x_didi_key != config.DIDI_TOOL_KEY:
        raise HTTPException(status_code=401, detail="bad key")


router = APIRouter(prefix="/voice", tags=["voice agent tools"], dependencies=[Depends(check_key)])


def _num(v):
    """Voice gives numbers as text sometimes ('dus', '10 kg', '2.5')."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v
    words = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
             "saat": 7, "aath": 8, "nau": 9, "das": 10, "dus": 10, "one": 1, "two": 2, "three": 3,
             "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "half": 0.5, "aadha": 0.5}
    s = str(v).strip().lower()
    if s in words:
        return words[s]
    num = "".join(ch for ch in s if ch.isdigit() or ch == ".")
    try:
        return float(num) if "." in num else int(num)
    except ValueError:
        return None


class Base(BaseModel):
    seller_id: str


def run(fn):
    """Run one tool in a transaction and shape the answer."""
    try:
        with tx() as conn:
            out = fn(conn)
        if isinstance(out, str):
            out = {"say": out}
        return {"ok": True, **out}
    except NeedsSellerApproval as e:
        return {"ok": True, "say": str(e)}
    except BusinessRuleError as e:
        return {"ok": False, "say": str(e)}


# ---------- briefing & questions ----------

@router.post("/briefing")
def get_briefing(body: Base):
    def f(conn):
        b = briefing.compose(conn, body.seller_id)
        return {"say": b["say"]}
    return run(f)


class Ask(Base):
    topic: str
    product: str | None = None


@router.post("/ask")
def ask(body: Ask):
    return run(lambda conn: briefing.answer(conn, body.seller_id, body.topic, body.product))


# ---------- production & stock ----------

class RecordBatch(Base):
    product: str
    quantity: float | str
    unit: str | None = None            # "packets", "kg", "grams": she may say it either way
    made_days_ago: int | str | None = 0
    correction: bool | str | None = False   # she says the amount just recorded was wrong
    separate: bool | str | None = False     # she confirmed this is a second, separate batch


def _yes(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "yes", "1")


@router.post("/record-batch")
def record_batch(body: RecordBatch):
    def f(conn):
        qty = _num(body.quantity)
        if qty is None:
            raise BusinessRuleError("How much did she make? Say the quantity.")
        p = inventory.find_product(conn, body.seller_id, body.product)
        amount = inventory.to_product_units(conn, p, float(qty), body.unit)
        packs = inventory.in_packs(conn, p["id"], amount)
        said = f"{amount:g} {p['unit']}" + (f" ({packs})" if packs else "")
        if _yes(body.correction):
            b = inventory.correct_batch(conn, body.seller_id, p["name"], amount)
            msg = (f"Corrected batch {b['code']} from {b['before']:g} to {said} of {b['product']}. "
                   "No new batch was added. Total stock is now "
                   f"{inventory.available_qty(conn, p['id']):g} {p['unit']}.")
        else:
            last = inventory.recent_batch(conn, p["id"])
            if last and not _yes(body.separate):
                # A second batch of the same thing minutes later is almost always a correction.
                # The code refuses to guess: the agent must ask her and call again.
                raise BusinessRuleError(
                    f"Nothing saved yet. A batch of {last['qty_made']:g} {p['unit']} of {p['name']} was recorded "
                    f"a few minutes ago ({last['code']}). Ask her: is {said} a correction of that amount, "
                    "or a second, separate batch? Then call record_batch again with correction=true or "
                    "separate=true.")
            made = today() - timedelta(days=int(_num(body.made_days_ago) or 0))
            b = inventory.add_batch(conn, body.seller_id, p["name"], amount, made)
            msg = (f"Recorded batch {b['code']}: {said} of {b['product']}, "
                   f"best before {b['best_before']}. It is now on sale. If she says this amount is wrong, "
                   "call record_batch again with correction=true; never record a second batch to fix it.")
        if b["filled_orders"]:
            msg += (" It first went to the orders that were waiting for it: order"
                    f"{'s' if len(b['filled_orders']) > 1 else ''} {', '.join(map(str, b['filled_orders']))} "
                    "now have everything and can be packed.")
        left = [t for t in inventory.to_make(conn, body.seller_id) if t["product"] == b["product"]]
        if left:
            msg += f" Still to make for orders: {left[0]['qty']:g} {left[0]['unit']} more."
        return msg
    return run(f)


class StockCount(Base):
    product: str
    quantity: float | str


@router.post("/stock-count")
def stock_count(body: StockCount):
    def f(conn):
        qty = _num(body.quantity)
        if qty is None:
            raise BusinessRuleError("Say how much is left.")
        r = inventory.correct_stock(conn, body.seller_id, body.product, float(qty))
        return f"{r['product']} stock corrected from {r['before']:g} to {r['after']:g} {r['unit']}."
    return run(f)


# ---------- orders ----------

class UpdateOrder(Base):
    action: str                        # delay | cancel | packed | delivered | payment_received
    order_ref: str | int | None = None
    customer_name: str | None = None
    days: int | str | None = None


@router.post("/update-order")
def update_order(body: UpdateOrder):
    def f(conn):
        o = orders.find_open_order(conn, body.seller_id,
                                   str(body.order_ref) if body.order_ref else None, body.customer_name)
        return orders.update_order(conn, body.seller_id, o, body.action, _num(body.days))
    return run(f)


class ManualOrder(Base):
    customer_name: str
    product: str
    packs: int | str
    pack: str | None = None
    customer_phone: str | None = None
    delivery_mode: str = "pickup"


@router.post("/manual-order")
def manual_order(body: ManualOrder):
    """An order she took herself (in person or by phone), so stock and money stay right."""
    def f(conn):
        packs = _num(body.packs)
        if not packs:
            raise BusinessRuleError("How many packs?")
        sk = inventory.find_sku(conn, body.seller_id, body.product, body.pack)
        if body.customer_phone:
            c = orders.get_or_create_customer(conn, body.seller_id, body.customer_phone, body.customer_name)
        else:
            try:
                c = orders.find_customer(conn, body.seller_id, body.customer_name)
            except BusinessRuleError:   # walk-in customer with no phone number
                cur = conn.execute(
                    "INSERT OR IGNORE INTO customers (seller_id, name, phone, created_at) VALUES (?,?,?,?)",
                    (body.seller_id, body.customer_name, f"walkin:{body.customer_name.lower()}", now_iso()))
                c = {"id": cur.lastrowid} if cur.rowcount else orders.find_customer(
                    conn, body.seller_id, body.customer_name)
        r = orders.create_order(conn, body.seller_id, c["id"], [{"sku_id": sk["id"], "packs": int(packs)}],
                                body.delivery_mode if body.delivery_mode in ("pickup", "delivery") else "pickup",
                                "manual", skip_approval=True)
        return f"Order {r['order_id']} recorded for {body.customer_name}: {r['summary']}, {r['total']:g} rupees."
    return run(f)


# ---------- issues ----------

class Decide(Base):
    issue_id: int | str
    decision: str                      # refund | resend | reject | approve | release_batch | discard_batch | done
    note: str | None = None


@router.post("/decide-issue")
def decide_issue(body: Decide):
    def f(conn):
        iid = _num(body.issue_id)
        if not iid:
            raise BusinessRuleError("Which issue number?")
        return safety.resolve_issue(conn, body.seller_id, int(iid), body.decision, body.note)
    return run(f)


# ---------- availability, products, profile ----------

class Availability(Base):
    action: str                        # pause | resume
    days: int | str | None = None


@router.post("/availability")
def availability(body: Availability):
    def f(conn):
        if body.action == "resume":
            conn.execute("UPDATE sellers SET paused_until=NULL WHERE id=?", (body.seller_id,))
            log_event(conn, body.seller_id, "availability", "Orders resumed.")
            return "New orders are open again."
        days = int(_num(body.days) or 1)
        until = today() + timedelta(days=days - 1)
        conn.execute("UPDATE sellers SET paused_until=? WHERE id=?", (until.isoformat(), body.seller_id))
        log_event(conn, body.seller_id, "availability", f"Orders paused until {until:%d %b}.")
        return (f"No new orders until {until:%d %B}. Customers who ask are told she is back after that. "
                "Existing orders still need to be packed.")
    return run(f)


class AddProduct(Base):
    product: str
    pack: str
    pack_qty: float | str
    price: float | str
    min_price: float | str | None = None
    shelf_life_days: int | str = 180
    unit: str = "kg"
    ingredients: str | None = None
    allergens: str | None = None


@router.post("/add-product")
def add_product(body: AddProduct):
    def f(conn):
        r = listings.add_product(conn, body.seller_id, body.product, body.pack,
                                 float(_num(body.pack_qty) or 0), float(_num(body.price) or 0),
                                 _num(body.min_price), int(_num(body.shelf_life_days) or 180),
                                 body.unit, body.ingredients, body.allergens)
        return (f"Saved {r['product']} {r['pack']} at {r['price']:g} rupees; lowest price "
                f"{r['min_price']:g} rupees.")
    return run(f)


class SetPrice(Base):
    product: str
    pack: str | None = None
    price: float | str | None = None
    min_price: float | str | None = None


@router.post("/set-price")
def set_price(body: SetPrice):
    def f(conn):
        r = listings.set_price(conn, body.seller_id, body.product, body.pack,
                               _num(body.price), _num(body.min_price))
        return f"{r['product']} {r['pack']} is now {r['price']:g} rupees, lowest {r['min_price']:g}."
    return run(f)


UPI_HANDLES = {"canara", "cnrb", "okaxis", "oksbi", "okicici", "okhdfcbank", "ybl", "ibl", "axl", "paytm", "upi",
               "sbi", "icici", "hdfc", "hdfcbank", "axis", "axisbank", "kotak", "pnb", "boi", "apl", "ptyes",
               "ptsbi", "ptaxis", "pthdfc", "fbl", "yesbank", "idfcbank", "federal", "barodampay", "unionbank",
               "aubank", "jupiteraxis", "slice", "naviaxis", "freecharge", "airtel", "jio", "indus", "rbl", "dbs"}


def _upi_from_handle(text: str):
    """'rehaan.canara' or 'rehaan canara' (the speech engine lost the @) -> rehaan@canara."""
    import re
    t = text.strip().lower().replace("ok ", "ok")
    m = re.fullmatch(r"([a-z0-9][a-z0-9._-]{1,60}?)[\s.]+([a-z]{2,15})", t)
    if m and m.group(2) in UPI_HANDLES:
        return f"{m.group(1).replace(' ', '')}@{m.group(2)}"
    return None


class Profile(Base):
    field: str                         # upi_id | fssai_number | call_time | village | delivery_note | language
    value: str

    @field_validator("field")
    @classmethod
    def allowed(cls, v):
        if v not in {"upi_id", "fssai_number", "call_time", "village", "delivery_note", "language"}:
            raise ValueError("field not allowed")
        return v


@router.post("/update-profile")
def update_profile(body: Profile):
    def f(conn):
        value = body.value.strip()
        if body.field == "call_time":
            digits = "".join(ch for ch in value if ch.isdigit())
            if not digits:
                raise BusinessRuleError("Say the time, like 8 or 7:30.")
            h, m = (int(digits[:-2]), int(digits[-2:])) if len(digits) > 2 else (int(digits), 0)
            if not (5 <= h <= 11):
                raise BusinessRuleError("The morning call can be between 5 and 11 in the morning.")
            value = f"{h:02d}:{m:02d}"
        if body.field == "upi_id":                       # "rehaan at the rate ok axis" -> rehaan@okaxis
            from ..services.onboarding import spoken_upi
            value = spoken_upi(value, True) or _upi_from_handle(value) or value.replace(" ", "").lower()
        if body.field == "upi_id" and "@" not in value:
            raise BusinessRuleError("Could not catch the bank part of the UPI id. Ask her once to say it "
                                    "like name at the rate bank; if it still fails, tell her she can type it in the app.")
        conn.execute(f"UPDATE sellers SET {body.field}=? WHERE id=?", (value, body.seller_id))
        log_event(conn, body.seller_id, "profile", f"{body.field} set to {value}.")
        return f"Saved the {body.field.replace('_', ' ').replace('upi id', 'UPI id').replace('fssai number', 'food licence (F S S A I) number')}: {value}."
    return run(f)


# ---------- government schemes & FSSAI ----------

class Schemes(Base):
    field: str | None = None           # a detail she just told: age | state | shg_months | workers | new_unit |
    value: str | int | float | bool | None = None   # loan_need | project_cost | loan_default | family_income


@router.post("/schemes")
def find_schemes(body: Schemes):
    """Saves one answer (if given) and returns either the next question or the best two schemes."""
    def f(conn):
        st = schemes.answer_and_check(conn, body.seller_id, body.field, body.value)
        return {"say": st["say"], "next_field": st["next_field"],
                "eligible": [r["scheme"] for r in st["eligible"]]}
    return run(f)


class Fssai(Base):
    action: str = "status"             # status | turnover | document | applied | registered
    value: str | int | float | None = None   # turnover amount, document name, or the 14-digit number
    have: bool | str | None = True


@router.post("/fssai")
def fssai_tool(body: Fssai):
    def f(conn):
        a = body.action.strip().lower()
        if a == "turnover":
            fssai.set_turnover(conn, body.seller_id, body.value)
        elif a == "document":
            doc = str(body.value or "").lower().replace(" ", "_")
            doc = {"id": "identity_proof", "identity": "identity_proof", "id_proof": "identity_proof",
                   "address": "kitchen_address_proof", "address_proof": "kitchen_address_proof",
                   "products": "product_list", "photograph": "photo"}.get(doc, doc)
            have = body.have if isinstance(body.have, bool) else not str(body.have).lower().startswith(("n", "f"))
            fssai.mark_document(conn, body.seller_id, doc, have)
        elif a == "applied":
            fssai.advance(conn, body.seller_id, "applied")
        elif a == "registered":
            fssai.advance(conn, body.seller_id, "registered", str(body.value or ""))
        elif a != "status":
            raise BusinessRuleError("Say status, turnover, document, applied or registered.")
        return {"say": fssai.explain(fssai.application(conn, body.seller_id))}
    return run(f)


@router.get("/ping")
def ping():
    return {"ok": True, "say": "Didi backend is reachable.", "time": now_iso()}

"""Read and admin API for the back-office dashboard (family, SHG coordinator, evaluators).

The frontend is not built yet; every screen it needs can be served from these endpoints.
Open /docs for the interactive list.
"""
from datetime import timedelta

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ..db import log_event, now_iso, row, rows, today, tx
from ..services import (BusinessRuleError, briefing, fssai, game, inventory, listings, orders, safety, sarvam_calls,
                        schemes, speech)

router = APIRouter(prefix="/api", tags=["back office"])


def guard(fn):
    try:
        with tx() as conn:
            return fn(conn)
    except BusinessRuleError as e:
        raise HTTPException(400, str(e))


# ---------- sellers ----------

class NewSeller(BaseModel):
    id: str | None = None              # made from her name when not given
    name: str
    phone: str
    language: str = "Hindi"
    village: str | None = None
    upi_id: str | None = None
    fssai_number: str | None = None
    call_time: str = "08:00"
    delivery_note: str | None = None


@router.get("/sellers")
def list_sellers():
    return guard(lambda c: rows(c.execute("SELECT * FROM sellers WHERE phone NOT LIKE 'old:%' ORDER BY created_at")))


def _new_id(conn, name: str) -> str:
    import re
    import secrets
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20] or "didi"
    while True:
        sid = f"{base}-{secrets.token_hex(2)}"
        if not conn.execute("SELECT 1 FROM sellers WHERE id=?", (sid,)).fetchone():
            return sid


@router.post("/sellers")
def create_seller(body: NewSeller):
    def f(conn):
        if not body.name.strip():
            raise BusinessRuleError("Please tell us your name.")
        phone = orders.normalize_phone(body.phone)
        if len(phone) < 12:
            raise BusinessRuleError("Please give a 10-digit mobile number.")
        old = row(conn.execute("SELECT id FROM sellers WHERE phone=?", (phone,)))
        if old:   # signing up again with the same number starts fresh; the old shop is archived, not deleted
            conn.execute("UPDATE sellers SET phone=? WHERE id=?", (f"old:{old['id']}:{phone}", old["id"]))
            conn.execute("DELETE FROM tg_chats WHERE seller_id=?", (old["id"],))
            log_event(conn, old["id"], "profile", "Archived: the same number signed up for a new shop.")
        body.id = body.id or _new_id(conn, body.name)
        conn.execute(
            "INSERT INTO sellers (id, name, phone, language, village, upi_id, fssai_number, call_time, "
            "delivery_note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (body.id, body.name.strip(), phone, body.language, body.village,
             body.upi_id, body.fssai_number, body.call_time, body.delivery_note, now_iso()))
        s = orders.seller(conn, body.id)
        return {"seller": s, "inbound_lookup": sarvam_calls.register_inbound_caller(s)}
    return guard(f)


@router.get("/sellers/find")
def find_seller(phone: str):
    """'I already have a shop': her mobile number -> her shop (id and name only)."""
    p = orders.normalize_phone(phone)
    r = guard(lambda c: c.execute("SELECT id, name, language FROM sellers WHERE phone=?", (p,)).fetchone())
    if not r:
        raise HTTPException(404, "No shop with this number yet.")
    return dict(r)


@router.get("/sellers/{sid}")
def get_seller(sid: str):
    return guard(lambda c: orders.seller(c, sid))


@router.get("/sellers/{sid}/overview")
def overview(sid: str):
    """Headline numbers and chart data for the dashboard home."""
    def f(conn):
        t = today()
        daily = []
        for i in range(13, -1, -1):
            d = t - timedelta(days=i)
            n = conn.execute("SELECT COUNT(*) FROM orders WHERE seller_id=? AND substr(created_at,1,10)=? "
                             "AND status!='cancelled' AND replacement_of IS NULL", (sid, d.isoformat())).fetchone()[0]
            daily.append({"date": d.isoformat(), "earned": orders.earnings(conn, sid, d, d), "orders": n})
        status = rows(conn.execute("SELECT status, COUNT(*) AS n FROM orders WHERE seller_id=? GROUP BY status", (sid,)))
        return {
            "seller": orders.seller(conn, sid),
            "earned_week": orders.earnings(conn, sid, t - timedelta(days=6), t),
            "earned_month": orders.earnings(conn, sid, t.replace(day=1), t),
            "pending_payments": orders.pending_payments(conn, sid),
            "orders_by_status": status,
            "to_pack": orders.to_pack(conn, sid),
            "stock": _with_packs(conn, [{**inventory.stock_plan(conn, p), "product_id": p["id"]}
                                        for p in inventory.products(conn, sid)], "available"),
            "expiring": inventory.expiring_soon(conn, sid),
            "open_issues": safety.open_issues(conn, sid),
            "customers": conn.execute("SELECT COUNT(*) FROM customers WHERE seller_id=?", (sid,)).fetchone()[0],
            "daily": daily,
        }
    return guard(f)


@router.get("/sellers/{sid}/briefing")
def preview_briefing(sid: str):
    """What the next morning call will say (does not mark promises as read back)."""
    return guard(lambda c: briefing.compose(c, sid, mark_read=False))


@router.get("/sellers/{sid}/shop-links")
def shop_links(sid: str):
    """Where customers can reach her shop: her own Telegram bot link."""
    from ..services import telegram_shop
    return guard(lambda c: {"telegram": telegram_shop.shop_link(orders.seller(c, sid)["id"])})


@router.post("/sellers/{sid}/call-now")
def call_now(sid: str, kind: str = "briefing"):
    return guard(lambda c: sarvam_calls.place_call(c, orders.seller(c, sid), kind, "requested from dashboard"))


# ---------- products, batches ----------

@router.get("/sellers/{sid}/products")
def products(sid: str):
    def f(conn):
        out = []
        for p in inventory.products(conn, sid, active_only=False):
            p["skus"] = inventory.skus_for(conn, p["id"])
            p["recipe"] = rows(conn.execute("SELECT material, qty_per_unit, unit, cost_per_unit FROM recipes "
                                            "WHERE product_id=?", (p["id"],)))
            p["plan"] = inventory.stock_plan(conn, p)
            out.append(p)
        return out
    return guard(f)


@router.get("/sellers/{sid}/catalogue")
def catalogue(sid: str):
    return guard(lambda c: inventory.catalogue(c, sid))


class NewBatch(BaseModel):
    product: str
    qty: float
    made_days_ago: int = 0


@router.post("/sellers/{sid}/batches")
def add_batch(sid: str, body: NewBatch):
    return guard(lambda c: inventory.add_batch(c, sid, body.product, body.qty,
                                               today() - timedelta(days=body.made_days_ago)))


def _with_packs(conn, items: list[dict], qty_key: str) -> list[dict]:
    """Add how many of her main pack the amount makes: she and her customers count in packets."""
    for it in items:
        pk = inventory.main_pack(conn, it["product_id"]) if it.get("product_id") else None
        it["pack_label"] = pk["label"] if pk else None
        it["packs"] = int((it[qty_key] or 0) / pk["qty"] + 1e-9) if pk and pk["qty"] > 0 else None
    return items


@router.get("/sellers/{sid}/batches")
def batches(sid: str):
    return guard(lambda c: _with_packs(c, rows(c.execute(
        "SELECT b.*, p.name AS product, p.unit, (SELECT COUNT(DISTINCT o.customer_id) FROM allocations a "
        "JOIN order_items i ON i.id=a.order_item_id JOIN orders o ON o.id=i.order_id WHERE a.batch_id=b.id "
        "AND o.status!='cancelled') AS customers FROM batches b JOIN products p ON p.id=b.product_id "
        "WHERE p.seller_id=? ORDER BY b.made_on DESC, b.id DESC", (sid,))), "qty_left"))


class StockCount(BaseModel):
    product: str
    qty: float


@router.post("/sellers/{sid}/stock-count")
def stock_count(sid: str, body: StockCount):
    """She counted what is really left; the newest batches are adjusted to match."""
    return guard(lambda c: inventory.correct_stock(c, sid, body.product, body.qty))


@router.get("/sellers/{sid}/batches/{code}")
def batch_trace(sid: str, code: str):
    return guard(lambda c: safety.batch_trace(c, sid, code))


class ListingReq(BaseModel):
    product: str
    platform: str = "meesho"
    language: str = "English"


@router.post("/sellers/{sid}/listing")
def listing(sid: str, body: ListingReq):
    return guard(lambda c: listings.generate_listing(c, sid, body.product, body.platform, body.language))


@router.get("/sellers/{sid}/label")
def label(sid: str, product: str, batch: str | None = None):
    return guard(lambda c: listings.label(c, sid, product, batch))


# ---------- orders, customers, messages ----------

@router.get("/sellers/{sid}/orders")
def list_orders(sid: str, status: str | None = None):
    def f(conn):
        q = ("SELECT o.*, c.name AS customer, c.phone FROM orders o JOIN customers c ON c.id=o.customer_id "
             "WHERE o.seller_id=?")
        args = [sid]
        if status:
            q += " AND o.status=?"
            args.append(status)
        out = rows(conn.execute(q + " ORDER BY o.id DESC LIMIT 200", args))
        for o in out:
            o["items"] = rows(conn.execute(
                "SELECT i.packs, i.unit_price, s.label, p.name AS product FROM order_items i JOIN skus s "
                "ON s.id=i.sku_id JOIN products p ON p.id=s.product_id WHERE i.order_id=?", (o["id"],)))
            o["batches"] = [b["code"] for b in safety.batches_in_order(conn, o["id"])]
        return out
    return guard(f)


class OrderAction(BaseModel):
    action: str
    days: int | None = None


@router.post("/sellers/{sid}/orders/{oid}/action")
def order_action(sid: str, oid: int, body: OrderAction):
    return guard(lambda c: {"result": orders.update_order(c, sid, orders.get_order(c, sid, oid),
                                                          body.action, body.days)})


@router.get("/sellers/{sid}/customers")
def customers(sid: str):
    return guard(lambda c: rows(c.execute(
        "SELECT c.*, COUNT(o.id) AS orders, COALESCE(SUM(CASE WHEN o.status!='cancelled' THEN o.total END),0) "
        "AS spent, MAX(o.created_at) AS last_order FROM customers c LEFT JOIN orders o ON o.customer_id=c.id "
        "WHERE c.seller_id=? GROUP BY c.id ORDER BY last_order DESC", (sid,))))


@router.get("/sellers/{sid}/messages")
def messages(sid: str, customer_id: int | None = None, limit: int = 200):
    def f(conn):
        q = ("SELECT m.*, c.name AS customer, c.phone FROM messages m LEFT JOIN customers c ON c.id=m.customer_id "
             "WHERE m.seller_id=?")
        args: list = [sid]
        if customer_id:
            q += " AND m.customer_id=?"
            args.append(customer_id)
        return rows(conn.execute(q + " ORDER BY m.id DESC LIMIT ?", (*args, limit)))[::-1]
    return guard(f)


# ---------- issues, calls, audit ----------

@router.get("/sellers/{sid}/issues")
def issues(sid: str, status: str | None = None):
    q = ("SELECT i.*, c.name AS customer FROM issues i LEFT JOIN customers c ON c.id=i.customer_id "
         "WHERE i.seller_id=?" + (" AND i.status=?" if status else "") + " ORDER BY i.id DESC")
    return guard(lambda c: rows(c.execute(q, (sid, status) if status else (sid,))))


class Decision(BaseModel):
    decision: str
    note: str | None = None


@router.post("/sellers/{sid}/issues/{iid}/decide")
def decide(sid: str, iid: int, body: Decision):
    return guard(lambda c: {"result": safety.resolve_issue(c, sid, iid, body.decision, body.note)})


@router.get("/sellers/{sid}/calls")
def calls(sid: str):
    return guard(lambda c: rows(c.execute("SELECT * FROM calls WHERE seller_id=? ORDER BY id DESC LIMIT 50", (sid,))))


@router.get("/sellers/{sid}/events")
def events(sid: str, limit: int = 100):
    return guard(lambda c: rows(c.execute("SELECT * FROM events WHERE seller_id=? ORDER BY id DESC LIMIT ?",
                                          (sid, limit))))


# ---------- game layer, manual orders, voice + translation for the app ----------

@router.get("/sellers/{sid}/game")
def game_state(sid: str):
    """XP, level, shop stage, diya streak, badges and today's quests, all from real data."""
    return guard(lambda c: game.game_state(c, sid))


class NewOrder(BaseModel):
    customer_name: str
    product: str
    packs: int
    pack: str | None = None
    customer_phone: str | None = None
    delivery_mode: str = "pickup"


@router.post("/sellers/{sid}/orders")
def add_manual_order(sid: str, body: NewOrder):
    """An order she took herself (in person or by phone). Same rules as the voice tool."""
    from .voice_tools import ManualOrder, manual_order
    r = manual_order(ManualOrder(seller_id=sid, **body.model_dump()))
    if not r.get("ok"):
        raise HTTPException(400, r.get("say"))
    return r


class SpeechReq(BaseModel):
    text: str
    language: str = "hi-IN"


@router.post("/tts")
def tts(body: SpeechReq):
    """Sarvam text-to-speech (cached on disk). 503 means: use the browser voice instead."""
    from fastapi.responses import Response
    audio = speech.tts(body.text, body.language)
    if not audio:
        raise HTTPException(503, "tts unavailable")
    return Response(audio, media_type="audio/mpeg")


@router.post("/translate")
def translate(body: SpeechReq):
    """English text from the backend (briefing, Didi's replies) -> the app's language (cached)."""
    return {"text": speech.translate(body.text, body.language)}


# ---------- settings, products and prices from the app (same rules as the voice tools) ----------

def _tool(result: dict):
    if not result.get("ok"):
        raise HTTPException(400, result.get("say") or "Not allowed")
    return result


class ProfileField(BaseModel):
    field: str
    value: str


@router.post("/sellers/{sid}/profile")
def set_profile(sid: str, body: ProfileField):
    from .voice_tools import Profile, update_profile
    try:
        p = Profile(seller_id=sid, field=body.field, value=body.value)
    except ValueError:
        raise HTTPException(400, "That setting cannot be changed here.")
    return _tool(update_profile(p))


class Pause(BaseModel):
    action: str
    days: int | None = None


# ---------- government schemes & FSSAI ----------

@router.get("/sellers/{sid}/schemes")
def scheme_state(sid: str):
    return guard(lambda c: schemes.answer_and_check(c, sid))


class SchemeAnswer(BaseModel):
    field: str
    value: str | int | float | bool


@router.post("/sellers/{sid}/schemes")
def scheme_answer(sid: str, body: SchemeAnswer):
    return guard(lambda c: schemes.answer_and_check(c, sid, body.field, body.value))


@router.get("/sellers/{sid}/fssai")
def fssai_state(sid: str):
    return guard(lambda c: fssai.state(c, sid))


class FssaiStep(BaseModel):
    action: str                        # turnover | document | applied | registered
    value: str | int | float | None = None
    have: bool = True


@router.post("/sellers/{sid}/fssai")
def fssai_step(sid: str, body: FssaiStep):
    def f(c):
        if body.action == "turnover":
            fssai.set_turnover(c, sid, body.value)
        elif body.action == "document":
            fssai.mark_document(c, sid, str(body.value), body.have)
        elif body.action in ("applied", "registered"):
            fssai.advance(c, sid, body.action, None if body.value is None else str(body.value))
        else:
            raise BusinessRuleError("Unknown step.")
        return fssai.state(c, sid)
    return guard(f)


@router.post("/sellers/{sid}/availability")
def set_availability(sid: str, body: Pause):
    from .voice_tools import Availability, availability
    return _tool(availability(Availability(seller_id=sid, action=body.action, days=body.days)))


class Price(BaseModel):
    product: str
    pack: str | None = None
    price: float | None = None
    min_price: float | None = None


@router.post("/sellers/{sid}/price")
def change_price(sid: str, body: Price):
    from .voice_tools import SetPrice, set_price
    return _tool(set_price(SetPrice(seller_id=sid, **body.model_dump())))


class NewProduct(BaseModel):
    product: str
    pack: str
    pack_qty: float
    price: float
    min_price: float | None = None
    shelf_life_days: int = 180
    unit: str = "kg"
    ingredients: str | None = None
    allergens: str | None = None


@router.post("/sellers/{sid}/products")
def new_product(sid: str, body: NewProduct):
    from .voice_tools import AddProduct, add_product
    return _tool(add_product(AddProduct(seller_id=sid, **body.model_dump())))


FACES = {"priya", "mohan", "kamla", "ramesh", "sunita", "hari", "arjun"}


class FacePick(BaseModel):
    face: str | None = None


@router.post("/sellers/{sid}/customers/{cid}/face")
def pick_face(sid: str, cid: int, body: FacePick):
    if body.face and body.face not in FACES:
        raise HTTPException(400, "Unknown face.")
    return guard(lambda c: c.execute("UPDATE customers SET face=? WHERE id=? AND seller_id=?",
                                     (body.face, cid, sid)).rowcount and {"ok": True} or {"ok": False})


# ---------- the mic button: speak to Didi ----------

class Command(BaseModel):
    text: str


@router.post("/sellers/{sid}/command")
def typed_command(sid: str, body: Command):
    from ..services import assistant
    seller = guard(lambda c: orders.seller(c, sid))
    return {"heard": body.text, **assistant.command(seller, body.text)}


@router.post("/sellers/{sid}/voice")
async def voice_command(sid: str, audio: UploadFile = File(...)):
    """WAV from the app's mic -> what she said -> what Didi did, in her language."""
    from ..services import assistant, llm
    seller = guard(lambda c: orders.seller(c, sid))
    data = await audio.read()
    if len(data) > 5_000_000:
        raise HTTPException(400, "Recording too long.")
    try:
        heard = assistant.transcribe(data, audio.filename or "speech.wav")
    except llm.LLMError as e:
        raise HTTPException(503, str(e))
    if not heard["text"]:
        return {"heard": "", "language": heard["language"], "say": "", "actions": []}
    return {"heard": heard["text"], "language": heard["language"], **assistant.command(seller, heard["text"])}


# ---------- onboarding: her setup conversation ----------

@router.get("/sellers/{sid}/setup")
def setup_state(sid: str):
    """The live checklist on the onboarding screen."""
    from ..services import onboarding
    r = guard(lambda c: onboarding.checklist(c, sid))
    if not r:
        raise HTTPException(404, "No such shop")
    return r


@router.get("/sellers/{sid}/setup/opening")
def setup_opening(sid: str):
    from ..services import onboarding
    s = guard(lambda c: orders.seller(c, sid))
    return {"say": onboarding.opening(s)}


class SetupTurn(BaseModel):
    history: list[dict]
    speak: bool = False        # also return Didi's voice for the reply


def _setup_reply(sid: str, history: list[dict], speak: bool) -> dict:
    """One setup turn, plus Didi's voice for the reply in the same response (saves a round trip)."""
    import base64
    from ..services import onboarding
    def f(conn):
        seller = orders.seller(conn, sid)
        r = onboarding.turn(conn, seller, history)
        return {**r, "state": onboarding.checklist(conn, sid), "_lang": onboarding.LANG_CODES.get(seller["language"], "hi-IN")}
    out = guard(f)
    lang = out.pop("_lang")
    parts = out.pop("parts", None) or [out.get("say") or ""]
    if speak and out.get("say"):
        # "noted ..." and the next question are voiced in parallel; the fixed questions come from the
        # cache after their first use. Sarvam's MP3 is raw frames, so the pieces simply join.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(len(parts)) as ex:
            pieces = list(ex.map(lambda t: speech.tts(t, lang), parts))
        audio = b"".join(pieces) if all(pieces) else None
        out["audio"] = base64.b64encode(audio).decode() if audio else None
    return out


@router.post("/sellers/{sid}/setup/turn")
def setup_turn(sid: str, body: SetupTurn):
    return _setup_reply(sid, body.history, body.speak)


@router.post("/sellers/{sid}/setup/talk")
async def setup_talk(sid: str, audio: UploadFile = File(...), history: str = Form("[]")):
    """Her voice in, Didi's words and voice out, in one request: hear -> think -> speak."""
    import json
    from fastapi.concurrency import run_in_threadpool
    from ..services import assistant, llm
    data = await audio.read()
    if len(data) > 5_000_000:
        raise HTTPException(400, "Recording too long.")
    try:
        heard = await run_in_threadpool(assistant.transcribe, data, audio.filename or "speech.wav")
    except llm.LLMError as e:
        raise HTTPException(503, str(e))
    if not heard.get("text"):
        return {"heard": "", "say": "", "audio": None}
    hist = [*json.loads(history or "[]"), {"role": "seller", "text": heard["text"]}]
    r = await run_in_threadpool(_setup_reply, sid, hist, True)
    return {"heard": heard["text"], **r}


@router.post("/sellers/{sid}/setup/voice")
async def setup_voice(sid: str, audio: UploadFile = File(...)):
    """Speech-to-text only; the screen then sends the words as a normal setup turn."""
    from ..services import assistant, llm
    data = await audio.read()
    if len(data) > 5_000_000:
        raise HTTPException(400, "Recording too long.")
    try:
        return assistant.transcribe(data, audio.filename or "speech.wav")
    except llm.LLMError as e:
        raise HTTPException(503, str(e))


# ---------- demo ----------

@router.post("/demo/reset")
def demo_reset():
    """Put the demo data back to the start (for presenting). Off when DIDI_ALLOW_DEMO_RESET=0."""
    from .. import config
    from ..db import tx as _tx
    if config.env("DIDI_ALLOW_DEMO_RESET", "1") == "0":
        raise HTTPException(403, "Demo reset is turned off on this server.")
    from scripts.seed_demo import seed
    with _tx() as c:
        s = c.execute("SELECT phone FROM sellers WHERE id='lakshmi'").fetchone()
        phone = s[0] if s else "+919000000000"
        for t in ("allocations", "order_items", "orders", "order_drafts", "reminders", "messages", "issues",
                  "calls", "events", "batches", "recipes", "skus", "products", "customers", "sellers"):
            c.execute(f"DELETE FROM {t}")
    seed(phone, reset=False)
    return {"ok": True, "say": "Demo data is back to the start."}


@router.post("/jobs/daily")
def run_daily_jobs():
    """Run the daily jobs now (expiry, reorder and payment reminders) instead of waiting."""
    from ..scheduler import daily_jobs
    return daily_jobs()


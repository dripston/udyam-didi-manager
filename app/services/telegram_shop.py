"""Telegram shop: customers order by tapping buttons, menu -> product -> how many -> confirm -> UPI.

No language model runs on a tap, so every answer is instant and can't be misread. Only a typed
question ("does it have garlic?", a message in Hindi) goes to Didi (customer_agent)."""
import re
from datetime import date
from html import escape

from .. import config
from ..db import now_iso, rows, tx
from . import BusinessRuleError, NeedsSellerApproval, customer_agent, inventory, messaging, orders

GREETING = re.compile(r"^\s*(/start|/menu|/orders|hi+|hello|hey|namaste|namaskar|menu|order|start|"
                      r"हाय|नमस्ते|नमस्कार|मेनू)\b", re.I)


def _btn(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def _kb(*rows_: list) -> dict:
    return {"inline_keyboard": [r for r in rows_ if r]}


def _store(conn, cid: int, direction: str, text: str) -> None:
    """Keep the chat on her dashboard like any other customer conversation."""
    conn.execute("INSERT INTO messages (seller_id, customer_id, direction, text, status, kind, created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (config.TELEGRAM_SELLER_ID, cid, direction, text,
                                            "received" if direction == "in" else "sent", "chat", now_iso()))


def _menu(conn, s: dict) -> tuple[str, dict | None]:
    if orders.is_paused(s):
        return (f"Namaste! 🙏 {escape(s['name'])} is not taking new orders until "
                f"{date.fromisoformat(s['paused_until']):%d %b}.", _kb([_btn("📦 My orders", "my")]))
    items = [c for c in inventory.catalogue(conn, s["id"]) if c["packs_available"] > 0]
    if not items:
        return "Namaste! 🙏 Everything is sold out right now. Please check again tomorrow.", \
            _kb([_btn("📦 My orders", "my")])
    where = f" from {escape(s['village'])}" if s.get("village") else ""
    return (f"Namaste! 🙏 Welcome to <b>{escape(s['name'])}</b>'s homemade foods{where}.\n"
            "Tap what you'd like to order:",
            _kb(*[[_btn(f"{c['product']} {c['pack']} · ₹{c['price']:g}", f"p:{c['sku_id']}")] for c in items[:20]],
                [_btn("📦 My orders", "my")]))


def _sku(conn, s: dict, sku_id: int) -> dict:
    sk = inventory.sku(conn, sku_id)
    if not sk or sk["seller_id"] != s["id"] or not sk["active"]:
        raise BusinessRuleError("That product is not available any more.")
    return sk


def _product(conn, s: dict, sku_id: int) -> tuple[str, dict]:
    sk = _sku(conn, s, sku_id)
    have = inventory.packs_available(conn, sk)
    if have <= 0:
        raise BusinessRuleError(f"{sk['product_name']} {sk['label']} just sold out.")
    top = min(have, 6, s["bulk_order_limit_packs"] or 6)
    nums = [_btn(str(n), f"q:{sku_id}:{n}") for n in range(1, top + 1)]
    return (f"<b>{escape(sk['product_name'])} {escape(sk['label'])}</b> · ₹{sk['price']:g} each\n"
            f"{have} in stock. How many packs?",
            _kb(nums[:3], nums[3:], [_btn("⬅ Back", "back")]))


def _summary(conn, s: dict, sku_id: int, n: int) -> tuple[str, dict]:
    sk = _sku(conn, s, sku_id)
    q = orders.quote_price(s, sk, n)
    where = escape(s.get("delivery_note") or "Pickup from her home")
    return (f"{n} × {escape(sk['product_name'])} {escape(sk['label'])} = <b>₹{q['total']:g}</b>\n"
            f"🏠 {where}\n\nPlace this order?",
            _kb([_btn("✅ Confirm order", f"c:{sku_id}:{n}"), _btn("✖ Cancel", "back")]))


def _confirm(conn, s: dict, cid: int, sku_id: int, n: int) -> tuple[str, dict | None]:
    try:
        o = orders.create_order(conn, s["id"], cid, [{"sku_id": sku_id, "packs": n}], "pickup", "telegram")
    except NeedsSellerApproval as e:
        return f"🙏 {escape(str(e))}", None
    _store(conn, cid, "in", f"Ordered {n} × pack {sku_id} on Telegram")
    text = (f"✅ <b>Order #{o['order_id']} placed!</b>\n{escape(o['summary'])} · ₹{o['total']:g}\n"
            f"Ready by {date.fromisoformat(o['due_date']):%d %b}.")
    if s.get("upi_id"):
        text += (f"\n\n💳 Pay ₹{o['total']:g} by UPI to:\n<code>{escape(s['upi_id'])}</code>\n"
                 f"(tap to copy, add note \"Order {o['order_id']}\")")
    _store(conn, cid, "out", re.sub(r"<[^>]+>", "", text))
    paid = [_btn("I've paid ✅", f"paid:{o['order_id']}")] if s.get("upi_id") else None
    return text, _kb(paid, [_btn("🛒 Order more", "menu")])


def _paid(conn, s: dict, cid: int, oid: int) -> str:
    o = orders.get_order(conn, s["id"], oid)
    if o["customer_id"] != cid:
        raise BusinessRuleError("That order number is not yours.")
    if orders.claim_payment(conn, s["id"], oid) == "already_paid":
        return f"Order #{oid} is already marked paid. Thank you! 🙏"
    _store(conn, cid, "in", f"Paid for order {oid} (Telegram button)")
    return (f"🙏 Thank you! {escape(s['name'])} will check her UPI and confirm order #{oid}.\n"
            "It is not confirmed yet.")


def _my_orders(conn, s: dict, cid: int) -> str:
    os_ = rows(conn.execute("SELECT id, status, due_date, total, payment_status FROM orders "
                            "WHERE seller_id=? AND customer_id=? ORDER BY id DESC LIMIT 5", (s["id"], cid)))
    if not os_:
        return "You have no orders yet."
    return "📦 <b>Your orders</b>\n" + "\n".join(
        f"#{o['id']} · ₹{o['total']:g} · {o['status']} · {o['payment_status']}" for o in os_)


def on_button(cb: dict) -> None:
    """A tapped button. Navigation edits the same message; a new menu comes as a new message."""
    chat = cb.get("message", {}).get("chat", {}).get("id")
    mid = cb.get("message", {}).get("message_id")
    data = cb.get("data") or ""
    messaging.telegram("answerCallbackQuery", callback_query_id=cb.get("id"))
    if not chat:
        return
    who = cb.get("from", {})
    name = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or None
    new = data in ("menu", "my")
    kb = None
    with tx() as conn:
        s = orders.seller(conn, config.TELEGRAM_SELLER_ID)
        cid = orders.get_or_create_customer(conn, s["id"], f"tg:{chat}", name)["id"]
        try:
            kind, *args = data.split(":")
            nums = [int(a) for a in args]
            if kind in ("menu", "back"):
                text, kb = _menu(conn, s)
            elif kind == "my":
                text = _my_orders(conn, s, cid)
            elif kind == "p":
                text, kb = _product(conn, s, *nums)
            elif kind == "q":
                text, kb = _summary(conn, s, *nums)
            elif kind == "c":
                text, kb = _confirm(conn, s, cid, *nums)
            elif kind == "paid":
                text, new = _paid(conn, s, cid, *nums), True
            else:
                return
        except BusinessRuleError as e:
            text, kb = f"Sorry: {escape(str(e))}", _kb([_btn("🛒 Back to menu", "menu")])
        except (ValueError, TypeError):
            return
    body = {"chat_id": chat, "text": text, "parse_mode": "HTML", "reply_markup": kb or _kb()}
    if new or not mid:
        messaging.telegram("sendMessage", **body)
    else:
        messaging.telegram("editMessageText", message_id=mid, **body)


def on_text(chat: int, text: str, name: str | None) -> None:
    """A typed message: a greeting opens the menu at once; anything else is a question for Didi."""
    if text.startswith("/orders"):
        with tx() as conn:
            s = orders.seller(conn, config.TELEGRAM_SELLER_ID)
            cid = orders.get_or_create_customer(conn, s["id"], f"tg:{chat}", name)["id"]
            reply, kb = _my_orders(conn, s, cid), _kb([_btn("🛒 Order", "menu")])
    elif GREETING.match(text) and len(text.split()) <= 3:
        with tx() as conn:
            s = orders.seller(conn, config.TELEGRAM_SELLER_ID)
            cid = orders.get_or_create_customer(conn, s["id"], f"tg:{chat}", name)["id"]
            reply, kb = _menu(conn, s)
            _store(conn, cid, "in", text)
    else:
        messaging.telegram("sendChatAction", chat_id=chat, action="typing")
        customer_agent.handle_message(config.TELEGRAM_SELLER_ID, f"tg:{chat}", text, name)
        return
    messaging.telegram("sendMessage", chat_id=chat, text=reply, parse_mode="HTML", reply_markup=kb or _kb())

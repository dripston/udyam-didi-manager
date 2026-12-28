"""Telegram shop: customers order by tapping buttons, menu -> product -> how many -> confirm -> UPI.

One bot serves every shop. Each seller shares her own link, t.me/<bot>?start=<seller id>; the chat is
then tied to her shop (tg_chats) until the customer opens another shop's link.

No language model runs on a tap, so every answer is instant and can't be misread. Only a typed
question ("does it have garlic?", a message in Hindi) goes to Didi (customer_agent)."""
import json
import re
from datetime import date, timedelta
from html import escape

from .. import config
from ..db import log_event, now, now_iso, row, rows, tx
from . import BusinessRuleError, NeedsSellerApproval, customer_agent, inventory, messaging, orders

GREETING = re.compile(r"^\s*(/start|/menu|/orders|hi+|hello|hey|namaste|namaskar|menu|order|start|"
                      r"हाय|नमस्ते|नमस्कार|मेनू)\b", re.I)


_bot_name: str | None = None


def bot_username() -> str | None:
    global _bot_name
    if _bot_name is None and config.TELEGRAM_BOT_TOKEN:
        _bot_name = (messaging.telegram("getMe").get("result") or {}).get("username")
    return _bot_name


def shop_link(seller_id: str) -> str | None:
    name = bot_username()
    return f"https://t.me/{name}?start={seller_id}" if name else None


def _pin(conn, chat, sid: str) -> None:
    conn.execute("INSERT INTO tg_chats (chat_id, seller_id, updated_at) VALUES (?,?,?) ON CONFLICT(chat_id) "
                 "DO UPDATE SET seller_id=excluded.seller_id, updated_at=excluded.updated_at",
                 (str(chat), sid, now_iso()))


def _shop(conn, chat, start: str | None = None) -> dict | None:
    """The shop this chat is talking to: the link they opened, else the last one they picked.
    None when we do not know (the customer then picks from the list) - unless there is only one shop."""
    sid = None
    if start and row(conn.execute("SELECT id FROM sellers WHERE id=?", (start,))):
        sid = start
        _pin(conn, chat, sid)
    if not sid:
        r = row(conn.execute("SELECT seller_id FROM tg_chats t JOIN sellers s ON s.id=t.seller_id WHERE chat_id=?",
                             (str(chat),)))
        sid = r["seller_id"] if r else None
    if not sid:
        ids = [r["id"] for r in conn.execute("SELECT id FROM sellers WHERE phone NOT LIKE 'old:%' LIMIT 2")]
        if len(ids) != 1:
            return None
        sid = ids[0]
    return orders.seller(conn, sid)


def _shops(conn) -> tuple[str, dict]:
    """Every shop, newest first, as buttons."""
    rows_ = conn.execute("SELECT id, name, village FROM sellers WHERE phone NOT LIKE 'old:%' ORDER BY created_at DESC LIMIT 12").fetchall()
    return ("Namaste! 🙏 Which shop would you like to order from?\n"
            "<i>Tip: the seller's own link opens her shop directly.</i>",
            _kb(*[[_btn(f"🏪 {r['name']}" + (f" · {r['village']}" if r["village"] else ""), f"s:{r['id']}")]
                  for r in rows_]))


def _btn(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def _kb(*rows_: list) -> dict:
    return {"inline_keyboard": [r for r in rows_ if r]}


def _store(conn, cid: int, direction: str, text: str) -> None:
    """Keep the chat on her dashboard like any other customer conversation."""
    sid = row(conn.execute("SELECT seller_id FROM customers WHERE id=?", (cid,)))["seller_id"]
    conn.execute("INSERT INTO messages (seller_id, customer_id, direction, text, status, kind, created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (sid, cid, direction, text,
                                            "received" if direction == "in" else "sent", "chat", now_iso()))


def _menu(conn, s: dict) -> tuple[str, dict | None]:
    if orders.is_paused(s):
        return (f"Namaste! 🙏 {escape(s['name'])} is not taking new orders until "
                f"{date.fromisoformat(s['paused_until']):%d %b}.", _kb([_btn("📦 My orders", "my")]))
    items = inventory.catalogue(conn, s["id"])
    if not items:
        return (f"Namaste! 🙏 This is <b>{escape(s['name'])}</b>'s shop. Everything is sold out right now. "
                "Please check again tomorrow."), \
            _kb([_btn("📦 My orders", "my")])
    where = f" from {escape(s['village'])}" if s.get("village") else ""
    return (f"Namaste! 🙏 Welcome to <b>{escape(s['name'])}</b>'s homemade foods{where}.\n"
            "Tap what you'd like to order:",
            _kb(*[[_btn(f"{c['product']} {c['pack']} · ₹{c['price']:g}" + ("" if c["packs_available"] else " · made fresh"),
                         f"p:{c['sku_id']}")] for c in items[:20]],
                [_btn("📦 My orders", "my"), _btn("🏪 Other shops", "shops")]))


def _sku(conn, s: dict, sku_id: int) -> dict:
    sk = inventory.sku(conn, sku_id)
    if not sk or sk["seller_id"] != s["id"] or not sk["active"]:
        raise BusinessRuleError("That product is not available any more.")
    return sk


def _product(conn, s: dict, sku_id: int) -> tuple[str, dict]:
    sk = _sku(conn, s, sku_id)
    have = inventory.packs_available(conn, sk)
    top = max(1, min(12, s["bulk_order_limit_packs"] or 12))   # bigger orders: type it, she approves
    nums = [_btn(str(n), f"q:{sku_id}:{n}") for n in range(1, top + 1)]
    ready = (f"{have} ready now; more is made fresh in {config.MAKE_DAYS} days." if have
             else f"Made fresh for you: ready in {config.MAKE_DAYS} days.")
    return (f"<b>{escape(sk['product_name'])} {escape(sk['label'])}</b> · ₹{sk['price']:g} each\n"
            f"{ready} How many packs?\n<i>Need more than {top}? Just type it, like \"20 packs\".</i>",
            _kb(*[nums[i:i + 4] for i in range(0, len(nums), 4)], [_btn("⬅ Back", "back")]))


def _offers_delivery(s: dict) -> bool:
    return (s.get("delivery_fee") or 0) > 0 or "deliver" in (s.get("delivery_note") or "").lower()


def _line(conn, s: dict, sku_id: int, n: int) -> tuple[str, float]:
    sk = _sku(conn, s, sku_id)
    total = orders.quote_price(s, sk, n)["total"]
    return f"{n} × {escape(sk['product_name'])} {escape(sk['label'])} = ₹{total:g}", total


def _summary(conn, s: dict, sku_id: int, n: int) -> tuple[str, dict]:
    line, _ = _line(conn, s, sku_id, n)
    note = escape(s.get("delivery_note") or "Pickup from her home")
    if not _offers_delivery(s):
        return (f"<b>{line}</b>\n🏠 {note}\n\nPlace this order?",
                _kb([_btn("✅ Confirm order", f"c:{sku_id}:{n}"), _btn("✖ Cancel", "back")]))
    fee = s.get("delivery_fee") or 0
    return (f"<b>{line}</b>\nℹ️ {note}\n\nPickup or home delivery?",
            _kb([_btn("🏠 Pickup", f"c:{sku_id}:{n}")],
                [_btn(f"🛵 Home delivery (+₹{fee:g})" if fee else "🛵 Home delivery (free)", f"d:{sku_id}:{n}")],
                [_btn("✖ Cancel", "back")]))


def _delivery(conn, s: dict, cid: int, sku_id: int, n: int) -> tuple[str, dict]:
    """Delivery chosen: confirm the saved address, or ask her customer to type one."""
    addr = row(conn.execute("SELECT address FROM customers WHERE id=?", (cid,)))["address"]
    if not addr:
        return _ask_address(conn, s, cid, sku_id, n)
    line, total = _line(conn, s, sku_id, n)
    fee = s.get("delivery_fee") or 0
    return (f"<b>{line}</b>\n🛵 Delivery ₹{fee:g} · total <b>₹{total + fee:g}</b>\n"
            f"📍 {escape(addr)}\n\nPlace this order?",
            _kb([_btn("✅ Confirm delivery", f"cd:{sku_id}:{n}")],
                [_btn("✏️ Change address", f"a:{sku_id}:{n}"), _btn("✖ Cancel", "back")]))


def _ask_address(conn, s: dict, cid: int, sku_id: int, n: int) -> tuple[str, dict]:
    conn.execute("UPDATE order_drafts SET status='used' WHERE customer_id=? AND status='tg_address'", (cid,))
    conn.execute("INSERT INTO order_drafts (seller_id, customer_id, payload, summary, total, after_message_id, status,"
                 " created_at) VALUES (?,?,?,?,?,?,?,?)",
                 (s["id"], cid, json.dumps({"sku": sku_id, "n": n}), "", 0, 0, "tg_address", now_iso()))
    return ("📍 Please type your full delivery address (house, street, village) and send it.",
            _kb([_btn("✖ Cancel", "back")]))


def _address_given(conn, s: dict, cid: int, text: str) -> tuple[str, dict] | None:
    """The message right after we asked for an address is the address."""
    d = row(conn.execute("SELECT * FROM order_drafts WHERE customer_id=? AND status='tg_address' AND created_at>=? "
                         "ORDER BY id DESC", (cid, (now() - timedelta(minutes=30)).isoformat(timespec="seconds"))))
    if not d:
        return None
    conn.execute("UPDATE order_drafts SET status='used' WHERE id=?", (d["id"],))
    if text.startswith("/"):
        return None
    if len(text) < 6:
        p = json.loads(d["payload"])
        return _ask_address(conn, s, cid, p["sku"], p["n"])
    conn.execute("UPDATE customers SET address=? WHERE id=?", (text[:300], cid))
    _store(conn, cid, "in", f"Delivery address: {text[:300]}")
    p = json.loads(d["payload"])
    return _delivery(conn, s, cid, p["sku"], p["n"])


def _confirm(conn, s: dict, cid: int, sku_id: int, n: int, mode: str = "pickup") -> tuple[str, dict | None]:
    addr = row(conn.execute("SELECT address FROM customers WHERE id=?", (cid,)))["address"] if mode == "delivery" else None
    if mode == "delivery" and not addr:
        return _ask_address(conn, s, cid, sku_id, n)
    try:
        o = orders.create_order(conn, s["id"], cid, [{"sku_id": sku_id, "packs": n}], mode, "telegram", addr)
    except NeedsSellerApproval as e:
        return f"🙏 {escape(str(e))}", None
    _store(conn, cid, "in", f"Ordered {n} × pack {sku_id} on Telegram")
    text = (f"✅ <b>Order #{o['order_id']} placed!</b>\n{escape(o['summary'])} · ₹{o['total']:g}\n"
            f"Ready by {date.fromisoformat(o['due_date']):%d %b}"
            + (f" ({escape(s['name'])} makes it fresh for you).\n" if o.get("made_to_order") else ".\n") +
            (f"🛵 Delivery to: {escape(addr)}" if addr else f"🏠 {escape(s.get('delivery_note') or 'Pickup from her home')}"))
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
    return (f"🙏 Thank you! We told {escape(s['name'])} you paid for order #{oid}.\n"
            "She will check her UPI app, and you will get a message right here the moment she confirms it.")


FEEDBACK = {3: "loved it", 2: "said it was OK", 1: "said something was wrong"}


def _feedback(conn, s: dict, cid: int, oid: int, score: int) -> tuple[str, dict | None]:
    """A tap on the buttons sent with "your order is delivered"."""
    o = row(conn.execute("SELECT id FROM orders WHERE id=? AND seller_id=? AND customer_id=?", (oid, s["id"], cid)))
    if not o or score not in FEEDBACK:
        raise BusinessRuleError("That order was not found.")
    cust = row(conn.execute("SELECT name, phone FROM customers WHERE id=?", (cid,)))
    who = cust["name"] or "A customer"
    log_event(conn, s["id"], "feedback", f"{who} {FEEDBACK[score]} (order {oid}, {score}/3).")
    if score == 1:
        return ("Sorry about that 🙏 Please type what went wrong and send it. "
                f"{escape(s['name'])} will see it, and if anyone felt unwell after eating, we act on it at once.",
                _kb([_btn("🛒 Back to menu", "menu")]))
    return ("Thank you! 🙏 I'll tell " + escape(s["name"]) + ". It means a lot to her.",
            _kb([_btn("🛒 Order again", "menu")]))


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
    new = data in ("menu", "my", "shops") or data.startswith("s:")
    kb = None
    with tx() as conn:
        if data.startswith("s:") and row(conn.execute("SELECT id FROM sellers WHERE id=?", (data[2:],))):
            _pin(conn, chat, data[2:])
        s = _shop(conn, chat)
        if data == "shops" or s is None:
            text, kb = _shops(conn)
            s = None
        else:
            cid = orders.get_or_create_customer(conn, s["id"], f"tg:{chat}", name)["id"]
            data = "menu" if data.startswith("s:") else data
        try:
            if s is None:
                raise LookupError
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
            elif kind == "d":
                text, kb = _delivery(conn, s, cid, *nums)
            elif kind == "a":
                text, kb = _ask_address(conn, s, cid, *nums)
            elif kind == "cd":
                text, kb = _confirm(conn, s, cid, *nums, mode="delivery")
            elif kind == "paid":
                text, new = _paid(conn, s, cid, *nums), True
            elif kind == "fb":
                (text, kb), new = _feedback(conn, s, cid, *nums), True
            else:
                return
        except BusinessRuleError as e:
            text, kb = f"Sorry: {escape(str(e))}", _kb([_btn("🛒 Back to menu", "menu")])
        except LookupError:
            pass
        except (ValueError, TypeError):
            return
    body = {"chat_id": chat, "text": text, "parse_mode": "HTML", "reply_markup": kb or _kb()}
    if new or not mid:
        messaging.telegram("sendMessage", **body)
    else:
        messaging.telegram("editMessageText", message_id=mid, **body)


def on_text(chat: int, text: str, name: str | None) -> None:
    """A typed message: an address we asked for, a greeting (opens the menu at once), else a question for Didi."""
    start = text.split(maxsplit=1)[1].strip() if text.startswith("/start ") else None
    with tx() as conn:
        s = _shop(conn, chat, start)
        if s is None:
            text_, kb_ = _shops(conn)
        else:
            cid = orders.get_or_create_customer(conn, s["id"], f"tg:{chat}", name)["id"]
            got = _address_given(conn, s, cid, text)
    if s is None:
        messaging.telegram("sendMessage", chat_id=chat, text=text_, parse_mode="HTML", reply_markup=kb_)
        return
    if got:
        messaging.telegram("sendMessage", chat_id=chat, text=got[0], parse_mode="HTML", reply_markup=got[1])
        return
    if text.startswith("/orders"):
        with tx() as conn:
            reply, kb = _my_orders(conn, s, cid), _kb([_btn("🛒 Order", "menu")])
    elif GREETING.match(text) and len(text.split()) <= 3:
        with tx() as conn:
            reply, kb = _menu(conn, s)
            _store(conn, cid, "in", text.split()[0])
    else:
        messaging.telegram("sendChatAction", chat_id=chat, action="typing")
        customer_agent.handle_message(s["id"], f"tg:{chat}", text, name)
        return
    messaging.telegram("sendMessage", chat_id=chat, text=reply, parse_mode="HTML", reply_markup=kb or _kb())

"""Messages to customers.

With WhatsApp Cloud API credentials, messages are really sent. Without them every message is
still stored with status 'simulated', so the whole flow can be demoed and shown on a dashboard.

Note: WhatsApp only allows free-form text within 24 hours of the customer's last message.
Reminders and recall notices sent later need an approved template in production; the adapter
falls back to the template named in WHATSAPP_FALLBACK_TEMPLATE when text is refused.
"""
import logging

import httpx

from .. import config
from . import sarvam_http
from ..db import now_iso, row

log = logging.getLogger("didi.messaging")
GRAPH = "https://graph.facebook.com/v21.0"


def whatsapp_enabled() -> bool:
    return bool(config.WHATSAPP_TOKEN and config.WHATSAPP_PHONE_NUMBER_ID)


def _send_whatsapp(phone: str, text: str) -> str:
    to = phone.lstrip("+")
    try:
        r = httpx.post(
            f"{GRAPH}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages",
            headers={"Authorization": f"Bearer {config.WHATSAPP_TOKEN}"},
            json={"messaging_product": "whatsapp", "to": to, "type": "text",
                  "text": {"body": text[:4096]}},
            timeout=15)
        if r.status_code < 300:
            return "sent"
        log.warning("WhatsApp send failed %s: %s", r.status_code, r.text[:300])
        template = config.env("WHATSAPP_FALLBACK_TEMPLATE")
        if template:
            r2 = httpx.post(
                f"{GRAPH}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages",
                headers={"Authorization": f"Bearer {config.WHATSAPP_TOKEN}"},
                json={"messaging_product": "whatsapp", "to": to, "type": "template",
                      "template": {"name": template, "language": {"code": "en"}}},
                timeout=15)
            if r2.status_code < 300:
                return "sent_template"
        return "failed"
    except httpx.HTTPError as e:
        log.warning("WhatsApp send error: %s", e)
        return "failed"


def telegram_secret() -> str:
    """Secret Telegram echoes in a header on every webhook call, derived from the bot token."""
    import hashlib
    return hashlib.sha256(f"didi:{config.TELEGRAM_BOT_TOKEN}".encode()).hexdigest()[:48]


# One kept-alive connection to Telegram: a fresh TLS handshake per reply cost 1.5-5 s on the small server.
_tg = httpx.Client(timeout=httpx.Timeout(15, connect=10),
                   limits=httpx.Limits(max_connections=10, max_keepalive_connections=5, keepalive_expiry=600))


def telegram(method: str, **payload) -> dict:
    try:
        r = _tg.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}", json=payload)
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Telegram %s error: %s", method, e)
        return {"ok": False}


def _send_telegram(chat: str, text: str, buttons: list | None = None) -> str:
    rows_ = buttons or [[{"text": "🛒 Order with buttons", "callback_data": "menu"}]]
    r = telegram("sendMessage", chat_id=chat.removeprefix("tg:"), text=text[:4096],
                 reply_markup={"inline_keyboard": rows_})
    if r.get("ok"):
        return "sent"
    log.warning("Telegram send failed: %s", r.get("description"))
    return "failed"


# Unicode blocks of Indian scripts -> Sarvam language codes
_SCRIPTS = [((0x0900, 0x097F), "hi-IN"), ((0x0980, 0x09FF), "bn-IN"), ((0x0A00, 0x0A7F), "pa-IN"),
            ((0x0A80, 0x0AFF), "gu-IN"), ((0x0B00, 0x0B7F), "od-IN"), ((0x0B80, 0x0BFF), "ta-IN"),
            ((0x0C00, 0x0C7F), "te-IN"), ((0x0C80, 0x0CFF), "kn-IN"), ((0x0D00, 0x0D7F), "ml-IN")]


def detect_language(text: str) -> str | None:
    """Language code from the script a customer writes in (Roman script -> None, keep English)."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for (lo, hi), code in _SCRIPTS:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
    return max(counts, key=counts.get) if counts else None


def translate(text: str, target: str | None) -> str:
    """English notice -> the customer's language with Sarvam Translate. Falls back to English."""
    if not target or target == "en-IN" or not config.SARVAM_API_KEY:
        return text
    try:
        r = sarvam_http.post("https://api.sarvam.ai/translate",
                       headers={"api-subscription-key": config.SARVAM_API_KEY},
                       json={"input": text, "source_language_code": "en-IN",
                             "target_language_code": target, "model": "sarvam-translate:v1"},
                       timeout=20)
        if r.status_code < 300:
            return r.json().get("translated_text") or text
        log.warning("translate failed %s: %s", r.status_code, r.text[:200])
    except httpx.HTTPError as e:
        log.warning("translate error: %s", e)
    return text


def record_incoming(conn, seller_id: str, customer_id: int, text: str) -> int:
    lang = detect_language(text)
    if lang:
        conn.execute("UPDATE customers SET language=? WHERE id=?", (lang, customer_id))
    return conn.execute(
        "INSERT INTO messages (seller_id, customer_id, direction, text, status, kind, created_at) "
        "VALUES (?,?,?,?,?,?,?)", (seller_id, customer_id, "in", text, "received", "chat", now_iso())).lastrowid


def send(conn, seller_id: str, customer_id: int, text: str, kind: str = "chat",
         buttons: list | None = None) -> str:
    """Send (or simulate) a message to a customer and store it. Returns the status.
    `buttons` (Telegram inline keyboard rows) replace the default "Order" button on Telegram."""
    cust = row(conn.execute("SELECT phone, language FROM customers WHERE id=?", (customer_id,)))
    if cust and kind != "chat":       # notices written by the system in English
        text = translate(text, cust["language"])
    if not cust or cust["phone"].startswith("walkin:"):
        status = "no_phone"          # walk-in customer: she tells them herself
    elif cust["phone"].startswith("tg:"):
        status = _send_telegram(cust["phone"], text, buttons) if config.TELEGRAM_BOT_TOKEN else "simulated"
    elif whatsapp_enabled():
        status = _send_whatsapp(cust["phone"], text)
    else:
        status = "simulated"
    conn.execute(
        "INSERT INTO messages (seller_id, customer_id, direction, text, status, kind, created_at) "
        "VALUES (?,?,?,?,?,?,?)", (seller_id, customer_id, "out", text, status, kind, now_iso()))
    return status

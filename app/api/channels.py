"""Incoming channels: WhatsApp Cloud API, the WhatsApp simulator, and Sarvam call webhooks."""
import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .. import config
from ..db import now_iso, row, rows, tx
from ..services import customer_agent

log = logging.getLogger("didi.channels")
router = APIRouter(tags=["channels"])


# ---------- WhatsApp Cloud API ----------

@router.get("/webhooks/whatsapp")
def whatsapp_verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                    challenge: str = Query("", alias="hub.challenge")):
    if mode == "subscribe" and token == config.WHATSAPP_VERIFY_TOKEN:
        return PlainTextResponse(challenge)
    raise HTTPException(403, "verification failed")


def _seller_for_number(phone_number_id: str) -> str | None:
    with tx() as conn:
        s = row(conn.execute("SELECT id FROM sellers WHERE wa_phone_number_id=?", (phone_number_id,)))
        if s:
            return s["id"]
        s = row(conn.execute("SELECT id FROM sellers WHERE id=?", (config.WHATSAPP_SELLER_ID,)))
        if s:
            return s["id"]                                  # the shop this WhatsApp number was set up for
        only = rows(conn.execute("SELECT id FROM sellers"))
        return only[0]["id"] if len(only) == 1 else None   # single-seller pilot


@router.post("/webhooks/whatsapp")
async def whatsapp_incoming(request: Request, background: BackgroundTasks):
    raw = await request.body()
    if config.WHATSAPP_APP_SECRET:                         # only Meta knows the app secret
        want = "sha256=" + hmac.new(config.WHATSAPP_APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, request.headers.get("X-Hub-Signature-256", "")):
            log.warning("WhatsApp webhook with a bad signature refused")
            raise HTTPException(403, "bad signature")
    data = json.loads(raw or b"{}")
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value", {})
            seller_id = _seller_for_number(v.get("metadata", {}).get("phone_number_id", ""))
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in v.get("contacts", [])}
            for st in v.get("statuses", []):                 # delivery reports: sent / delivered / read / failed
                errs = "; ".join(f"{e.get('code')} {e.get('title')} {e.get('error_data', {}).get('details', '')}"
                                 for e in st.get("errors", []))
                (log.warning if errs else log.info)("WhatsApp message to ...%s %s %s", st.get("recipient_id", "")[-4:],
                                                    st.get("status"), errs)
            for m in v.get("messages", []):
                if not seller_id:
                    log.warning("No seller for WhatsApp number %s", v.get("metadata"))
                    continue
                if m.get("type") == "text":
                    text = m["text"]["body"]
                elif m.get("type") == "button":
                    text = m["button"].get("text", "")
                elif m.get("type") == "interactive":
                    it = m["interactive"]
                    text = (it.get("button_reply") or it.get("list_reply") or {}).get("title", "")
                else:
                    text = f"[customer sent a {m.get('type')} message]"
                background.add_task(customer_agent.handle_message, seller_id, "+" + m["from"],
                                    text, names.get(m["from"]))
    return {"ok": True}   # Meta needs a fast 200; replies go out from the background task


# ---------- Telegram bot ----------

@router.post("/webhooks/telegram")
async def telegram_incoming(request: Request, background: BackgroundTasks):
    from ..services import messaging
    if not config.TELEGRAM_BOT_TOKEN or not hmac.compare_digest(
            request.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), messaging.telegram_secret()):
        raise HTTPException(403, "bad secret")
    m = (await request.json()).get("message") or {}
    chat, text = m.get("chat", {}).get("id"), (m.get("text") or "").strip()
    if not chat or m.get("chat", {}).get("type") != "private":
        return {"ok": True}
    if text.startswith("/start"):
        text = "Hi"                                      # the button Telegram shows a new customer
    elif not text:
        text = "[customer sent a photo or file]"
    who = m.get("from", {})
    name = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or None
    messaging.telegram("sendChatAction", chat_id=chat, action="typing")
    background.add_task(customer_agent.handle_message, config.TELEGRAM_SELLER_ID, f"tg:{chat}", text, name)
    return {"ok": True}


class SimMessage(BaseModel):
    seller_id: str
    phone: str
    text: str
    name: str | None = None


@router.post("/sim/customer-message", tags=["simulator"])
def simulate_customer(body: SimMessage):
    """Chat as a customer without WhatsApp. Returns Didi's reply."""
    reply = customer_agent.handle_message(body.seller_id, body.phone, body.text, body.name)
    return {"reply": reply}


# ---------- Sarvam call-end webhook ----------

@router.post("/webhooks/sarvam")
async def sarvam_webhook(request: Request):
    p = await request.json()
    meta = p.get("metadata") or {}
    variables = p.get("output_agent_variables") or p.get("final_agent_variables") or {}
    transcript = p.get("interaction_transcript") or []
    status = (p.get("connectivity_status") or ("connected" if p.get("deployment_id") else None)
              or p.get("completion_status") or "done")
    summary = variables.get("call_summary") or None
    with tx() as conn:
        call = None
        if meta.get("call_id"):
            call = row(conn.execute("SELECT * FROM calls WHERE id=?", (meta["call_id"],)))
        if not call and p.get("attempt_id"):
            call = row(conn.execute("SELECT * FROM calls WHERE attempt_id=?", (p["attempt_id"],)))
        if call:
            conn.execute("UPDATE calls SET status=?, interaction_id=?, duration=?, summary=COALESCE(?, summary), "
                         "transcript=?, updated_at=? WHERE id=?",
                         (status, p.get("interaction_id"), p.get("duration"), summary,
                          json.dumps(transcript, ensure_ascii=False), now_iso(), call["id"]))
        else:   # inbound call, or a call placed from the console
            seller_id = meta.get("seller_id") or variables.get("seller_id")
            if not seller_id:
                s = row(conn.execute("SELECT id FROM sellers WHERE phone=?", (p.get("user_phone_number"),)))
                seller_id = s["id"] if s else "unknown"
            ts = now_iso()
            conn.execute("INSERT INTO calls (seller_id, kind, status, attempt_id, interaction_id, duration, summary,"
                         " transcript, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (seller_id, "inbound" if p.get("deployment_id") else "outbound", status,
                          p.get("attempt_id"), p.get("interaction_id"), p.get("duration"), summary,
                          json.dumps(transcript, ensure_ascii=False), ts, ts))
    return {"ok": True}

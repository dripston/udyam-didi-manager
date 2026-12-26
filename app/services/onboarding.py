"""Her first conversation with Didi: setting up the shop by talking, not filling forms.

The same conversation runs on the phone (Sarvam agent, call_reason='setup') and in the browser
(the onboarding screen, when no call can be placed). Every answer is saved at once through the same
tools the phone agent uses, so the live checklist on screen fills in while she talks.
"""
import json
import re
import logging

from . import llm, speech
from .assistant import _executor, _fn, S, N

log = logging.getLogger("didi.onboarding")

LANG_CODES = {"Hindi": "hi-IN", "English": "en-IN", "Bengali": "bn-IN", "Gujarati": "gu-IN", "Kannada": "kn-IN",
              "Malayalam": "ml-IN", "Marathi": "mr-IN", "Odia": "od-IN", "Punjabi": "pa-IN", "Tamil": "ta-IN",
              "Telugu": "te-IN"}

TOOLS = [
    _fn("add_product", "Save one product and pack size she sells, with its price. Call once per pack size.",
        {"product": S, "pack": S, "pack_qty": N, "price": N, "min_price": N, "shelf_life_days": N, "unit": S,
         "ingredients": S, "allergens": S}, ["product", "pack", "pack_qty", "price"]),
    _fn("update_profile", "Save one detail of her shop. field: upi_id | call_time | village | delivery_note | fssai_number.",
        {"field": S, "value": S}, ["field", "value"]),
]

SYSTEM = """You are Didi, a warm business helper, on the first call with {name}, who makes home food \
products in {village}. You are setting up her shop by talking. Speak {language}, in short simple \
sentences, one question at a time, like a friendly older sister. Never use English words she may not know.

Collect, in this order, saving each answer IMMEDIATELY with a tool before asking the next thing:
1. What she makes (pickle, papad, masala...). For each product: pack sizes (like 250g, 500g, 1kg), the \
price of each pack, the lowest price she would accept, and how many days it stays good. Save each pack \
with add_product (pack_qty in kg: 250g = 0.25). Ask for ingredients and anything that could cause allergy \
(like peanuts) in one question.
2. Her UPI id for payments (looks like name@bank) -> update_profile upi_id.
3. Pickup from home, or delivery too, and to where -> update_profile delivery_note.
4. What time each morning Didi should call her (between 5 and 11) -> update_profile call_time.
5. Her FSSAI registration number if she has one -> update_profile fssai_number. If not, say that is fine, \
Didi will remind her later.

Already saved so far: {saved}
Rules: only dry foods that last at least 7 days are supported now; if she makes cooked or fresh food, say \
kindly it is coming later. If a tool says ok=false, explain the reason and ask again. Repeat numbers back \
to confirm. When everything is saved, thank her, tell her that tomorrow morning Didi will call with her \
day's work, and end with the exact word [DONE]."""

OPENING = ("Namaste {name}! I am Didi, your business helper. Let us set up your shop together. "
           "It takes about five minutes. First tell me: what do you make and sell?")


def checklist(conn, sid: str) -> dict:
    s = conn.execute("SELECT * FROM sellers WHERE id=?", (sid,)).fetchone()
    if not s:
        return {}
    s = dict(s)
    prods = [dict(r) for r in conn.execute(
        "SELECT p.name, k.label, k.price, k.min_price FROM products p JOIN skus k ON k.product_id=p.id "
        "WHERE p.seller_id=? AND k.active=1 ORDER BY p.id, k.qty", (sid,))]
    steps = [
        {"key": "name", "done": True, "value": s["name"]},
        {"key": "village", "done": bool(s["village"]), "value": s["village"]},
        {"key": "products", "done": bool(prods), "value": prods},
        {"key": "upi_id", "done": bool(s["upi_id"]), "value": s["upi_id"]},
        {"key": "delivery_note", "done": bool(s["delivery_note"]), "value": s["delivery_note"]},
        {"key": "call_time", "done": bool(s["call_time"]) and s["call_time"] != "08:00" or _said_time(conn, sid),
         "value": s["call_time"]},
        {"key": "fssai_number", "done": bool(s["fssai_number"]), "value": s["fssai_number"], "optional": True},
    ]
    need = [x for x in steps if not x.get("optional")]
    return {"seller": s, "steps": steps, "ready": all(x["done"] for x in need),
            "progress": round(sum(x["done"] for x in need) / len(need), 2)}


def _said_time(conn, sid):         # 08:00 is the default; count it once she confirmed it
    return bool(conn.execute("SELECT 1 FROM events WHERE seller_id=? AND kind='profile' AND text LIKE 'call_time%'",
                             (sid,)).fetchone())


def opening(seller: dict) -> str:
    return speech.translate(OPENING.format(name=seller["name"]), LANG_CODES.get(seller["language"], "hi-IN"))


UPI_RE = re.compile(r"[A-Za-z0-9._-]{2,}@[A-Za-z][A-Za-z0-9]{1,}")
NEXT_Q = {"products": "What do you make and sell? Tell me the pack size and price.",
          "upi_id": "What is your UPI id, for customers to pay you?",
          "delivery_note": "Do customers pick up from your home, or do you deliver?",
          "call_time": "What time should I call you each morning?",
          "name": "What is your name?", "village": "Which village or town are you in?"}


def turn(conn, seller: dict, history: list[dict]) -> dict:
    """history: [{"role": "didi"|"seller", "text": ...}] -> Didi's next line, what was saved, progress."""
    saved = checklist(conn, seller["id"])
    summary = "; ".join(f"{x['key']}={json.dumps(x['value'], ensure_ascii=False)}" for x in saved["steps"] if x["done"])
    msgs = [{"role": "system", "content": SYSTEM.format(name=seller["name"], village=seller["village"] or "her village",
                                                        language=seller["language"], saved=summary or "nothing yet")}]
    for h in history[-16:]:
        msgs.append({"role": "assistant" if h["role"] == "didi" else "user", "content": h["text"][:800]})
    execute = _executor(seller["id"], allowed={"add_product", "update_profile"})
    try:
        reply, log_ = llm.run_with_tools(msgs, TOOLS, execute)
    except llm.LLMError as e:
        log.error("setup turn failed: %s", e)
        reply, log_ = "", e.tool_log
        if not log_:
            reply = "Sorry, I did not catch that. Please say it again."
    said = next((h["text"] for h in reversed(history) if h["role"] == "seller"), "")
    upi = UPI_RE.search(said)
    if upi and not any(t["tool"] == "update_profile" and t["args"].get("field") == "upi_id" and t["result"].get("ok") for t in log_):
        r = execute("update_profile", {"field": "upi_id", "value": upi.group(0)})   # safety net: never lose a UPI id
        log_ = [*log_, {"tool": "update_profile", "args": {"field": "upi_id"}, "result": r}]
    done = "[DONE]" in reply
    reply = reply.replace("[DONE]", "").strip()
    if not reply:                                    # never claim "saved" unless something was
        ok = any(t["result"].get("ok") for t in log_)
        nxt = next((s for s in checklist(conn, seller["id"])["steps"] if not s["done"] and not s.get("optional")), None)
        reply = ("Saved. " if ok else "") + (NEXT_Q.get(nxt["key"], "What next?") if nxt else "Is there anything else to add?")
        reply = speech.translate(reply, LANG_CODES.get(seller["language"], "hi-IN")) if seller["language"] != "English" else reply
    return {"say": reply, "done": done,
            "saved": [{"tool": t["tool"], "ok": t["result"].get("ok"), "say": t["result"].get("say")} for t in log_]}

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
sentences, like a friendly older sister. Never use English words she may not know. Keep every reply under \
30 words and ask at most one or two things at a time. Her answers may be short ("250g", "30"): put them \
together with what she said before.

Collect, in this order. SAVE AS SOON AS YOU CAN, with a tool, before asking the next thing. Never say you saved something unless you called the tool in this turn:
1. Products. The moment you know a product, one pack size and its price, call add_product right away \
(pack_qty in kg: 250g = 0.25, 1kg = 1). If she did not say a lowest price, use the same price; do not ask. \
If she said how many days it stays good, pass shelf_life_days; if not, ask that once together with your \
next question. Then ask if she has other pack sizes or other products; if she says no, move on.
2. Her UPI id for payments (looks like name@bank) -> update_profile upi_id.
3. Pickup from home, or delivery too, and to where -> update_profile delivery_note.
4. What time each morning Didi should call her (between 5 and 11) -> update_profile call_time.
5. Her FSSAI registration number if she has one -> update_profile fssai_number. If not, say that is fine, \
Didi will remind her later.

Already saved so far: {saved}
Do not ask again for anything already saved, but if she corrects or spells out something already saved (\"it's R E H double A N\"), save the corrected value again with the tool. Rules: only dry foods that last at least 7 days are supported \
now; if she makes cooked or fresh food, say kindly it is coming later. If a tool says ok=false, explain the \
reason simply and ask again. After saving, say what you saved in a few words, then ask the next thing. \
When everything is saved, thank her, tell her that tomorrow morning Didi will call with her day's work, \
and end with the exact word [DONE]."""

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
MORE_Q = "Any other pack sizes or products? If not, tell me your UPI id, like name@bank."
FSSAI_Q = "Last question: do you have an FSSAI number? If not, that is fine."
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

    def saved_reply(tool_log):
        """Everything saved fine: say so and ask the next thing, without another model call."""
        if not tool_log or not all(t["result"].get("ok") for t in tool_log):
            return None                                  # a refusal needs the model to explain it
        said = " ".join(t["result"].get("say") or "" for t in tool_log).strip()
        steps = checklist(conn, seller["id"])["steps"]
        missing = [x for x in steps if not x["done"] and not x.get("optional")]
        if tool_log[-1]["tool"] == "add_product":
            nxt = MORE_Q if any(x["key"] == "upi_id" for x in missing) else "Any other pack sizes or products?"
        elif missing:
            nxt = NEXT_Q.get(missing[0]["key"], "What next?")
        elif not any(x["key"] == "fssai_number" and x["done"] for x in steps) and tool_log[-1]["args"].get("field") != "fssai_number":
            nxt = FSSAI_Q
        else:
            return None                                  # all done: let the model say goodbye + [DONE]
        out = f"{said} {nxt}"
        return speech.translate(out, LANG_CODES.get(seller["language"], "hi-IN")) if seller["language"] != "English" else out

    try:
        reply, log_ = llm.run_with_tools(msgs, TOOLS, execute, after_tools=saved_reply)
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

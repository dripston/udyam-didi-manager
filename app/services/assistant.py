"""The mic button in the seller app: she speaks, Didi acts.

Audio -> Sarvam speech-to-text (any Indian language, auto-detected) -> the LLM picks one of the
same tools the phone agent uses (app/api/voice_tools.py), so every limit and rule is identical
on the call and in the app. The reply comes back in the language she spoke.
"""
import json
import re
import logging

import httpx

from .. import config
from . import sarvam_http
from . import llm

log = logging.getLogger("didi.assistant")
STT_MODEL = config.env("DIDI_STT_MODEL", "saarika:v2.5")


def transcribe(audio: bytes, filename: str = "speech.wav") -> dict:
    """-> {"text", "language"}; raises llm.LLMError if speech-to-text fails."""
    if not config.SARVAM_API_KEY:
        raise llm.LLMError("SARVAM_API_KEY is not set")
    try:
        r = sarvam_http.post("https://api.sarvam.ai/speech-to-text",
                       headers={"api-subscription-key": config.SARVAM_API_KEY},
                       files={"file": (filename, audio, "audio/wav")},
                       data={"model": STT_MODEL, "language_code": "unknown"}, timeout=60)
    except httpx.HTTPError as e:
        raise llm.LLMError(str(e)) from e
    if r.status_code >= 300:
        raise llm.LLMError(f"speech-to-text HTTP {r.status_code}: {r.text[:200]}")
    j = r.json()
    return {"text": (j.get("transcript") or "").strip(), "language": j.get("language_code") or "hi-IN"}


def _fn(name, desc, props, required=()):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": list(required)}}}


S, N = {"type": "string"}, {"type": "number"}
TOOLS = [
    _fn("briefing", "Today's full summary: orders to pack, stock, money, issues.", {}),
    _fn("ask", "Answer one question she asks, e.g. how much stock is left, what she earned, today's orders. "
        "topic: earnings_today | earnings_week | earnings_month | pending_payments | stock | orders_today | best_sellers | issues.",
        {"topic": S, "product": S}, ["topic"]),
    _fn("record_batch", "She made a new batch of a product. She may say packets or kilos: pass the unit she said. "
        "If she says the amount just recorded is wrong, set correction=true (never add a second batch to fix it).",
        {"product": S, "quantity": N, "unit": S, "made_days_ago": N, "correction": {"type": "boolean"},
         "separate": {"type": "boolean"}}, ["product", "quantity"]),
    _fn("stock_count", "She TELLS you a number she counted (e.g. 'only 2 kg papad left'). Not for questions about stock.",
        {"product": S, "quantity": N}, ["product", "quantity"]),
    _fn("update_order", "Change an order. action: packed | delivered | delay | cancel | payment_received. Identify it by order number or customer name.",
        {"action": S, "order_ref": S, "customer_name": S, "days": N}, ["action"]),
    _fn("manual_order", "An order she took in person or by phone.",
        {"customer_name": S, "product": S, "packs": N, "pack": S, "customer_phone": S, "delivery_mode": S},
        ["customer_name", "product", "packs"]),
    _fn("decide_issue", "Her decision on a complaint or request. decision: refund | resend | reject | approve | release_batch | discard_batch | done.",
        {"issue_id": N, "decision": S}, ["issue_id", "decision"]),
    _fn("availability", "Pause new orders for some days, or resume. action: pause | resume.", {"action": S, "days": N}, ["action"]),
    _fn("set_price", "Change the price or lowest price of a pack.", {"product": S, "pack": S, "price": N, "min_price": N}, ["product"]),
    _fn("schemes", "Government schemes or loans she can get (PMFME, Mudra, SHG loans...). Call with no arguments to check; "
        "when she answers a question about herself, pass field (age | state | shg_months | workers | new_unit | loan_need | "
        "project_cost | loan_default | family_income) and value in her words.", {"field": S, "value": S}),
    _fn("fssai", "FSSAI food licence / registration help. action: status | turnover (value = sales per year) | "
        "document (value = photo | identity_proof | kitchen_address_proof | product_list) | applied | registered (value = 14-digit number).",
        {"action": S, "value": S}, ["action"]),
]

SYSTEM = """You are Didi, the business assistant inside the app of {name}, who sells home-made \
pickles, papad and masala from {village}. She just spoke to you through the mic.
- Always call a tool for facts: questions use `ask` or `briefing`. If she asks for something to be done, call the matching tool. If a detail is missing (which \
order, how much), ask one short question instead of guessing.
- Reply in 1-3 short, simple sentences in the SAME language and script she used. Use the tool's \
`say` text as the facts; never invent numbers, names or orders.
- If a tool returns ok=false, tell her the reason kindly.
- No medical advice. For health complaints she decides; you only record her decision."""


def _executor(seller_id: str, allowed: set | None = None):
    from ..api import voice_tools as vt
    handlers = {
        "briefing": lambda a: vt.get_briefing(vt.Base(seller_id=seller_id)),
        "ask": lambda a: vt.ask(vt.Ask(seller_id=seller_id, **a)),
        "record_batch": lambda a: vt.record_batch(vt.RecordBatch(seller_id=seller_id, **a)),
        "stock_count": lambda a: vt.stock_count(vt.StockCount(seller_id=seller_id, **a)),
        "update_order": lambda a: vt.update_order(vt.UpdateOrder(seller_id=seller_id, **a)),
        "manual_order": lambda a: vt.manual_order(vt.ManualOrder(seller_id=seller_id, **a)),
        "decide_issue": lambda a: vt.decide_issue(vt.Decide(seller_id=seller_id, **a)),
        "availability": lambda a: vt.availability(vt.Availability(seller_id=seller_id, **a)),
        "set_price": lambda a: vt.set_price(vt.SetPrice(seller_id=seller_id, **a)),
        "add_product": lambda a: vt.add_product(vt.AddProduct(seller_id=seller_id, **a)),
        "update_profile": lambda a: vt.update_profile(vt.Profile(seller_id=seller_id, **a)),
        "schemes": lambda a: vt.find_schemes(vt.Schemes(seller_id=seller_id, **a)),
        "fssai": lambda a: vt.fssai_tool(vt.Fssai(seller_id=seller_id, **a)),
    }
    if allowed is not None:
        handlers = {k: v for k, v in handlers.items() if k in allowed}

    def execute(name: str, args: dict) -> dict:
        args = {k: v for k, v in args.items() if v not in (None, "")}
        if name not in handlers:
            return {"ok": False, "say": f"Unknown tool {name}."}
        try:
            return handlers[name](args)
        except Exception as e:          # bad arguments from the model: tell it, don't crash
            log.warning("tool %s failed: %s", name, e)
            return {"ok": False, "say": "Some detail was missing or wrong. Ask her again."}
    return execute


SCRIPTS = [("Hindi", "\u0900", "\u097F"), ("Bengali", "\u0980", "\u09FF"), ("Punjabi", "\u0A00", "\u0A7F"),
           ("Gujarati", "\u0A80", "\u0AFF"), ("Odia", "\u0B00", "\u0B7F"), ("Tamil", "\u0B80", "\u0BFF"),
           ("Telugu", "\u0C00", "\u0C7F"), ("Kannada", "\u0C80", "\u0CFF"), ("Malayalam", "\u0D00", "\u0D7F")]
HINGLISH = re.compile(r"\b(hai|hain|kitn[aei]|kya|ka|ki|ke|ko|aaj|kal|karn[aei]|kar|ho|gaya|gayi|mera|meri|nahi|"
                      r"bata|batao|kitna|bana|banaya|diya|liya|wala|abhi|kaise|kab|kaha|aur|bhi|hua|hui)\b", re.I)


def reply_language(text: str) -> str:
    """The language she used, read from her words (the fast model does not reliably notice it itself)."""
    for name, lo, hi in SCRIPTS:
        if any(lo <= ch <= hi for ch in text):
            return f"{name}, in {name} script"
    if len(HINGLISH.findall(text)) >= 1:
        return "Hinglish: Hindi words written in English letters, like her message"
    return "English"


def command(seller: dict, text: str) -> dict:
    """One spoken (or typed) instruction -> {"say", "actions"}."""
    msgs = [{"role": "system", "content": SYSTEM.format(name=seller["name"], village=seller["village"] or "India")
             + f"\n- She wrote in {reply_language(text)}. Your reply must be in exactly that language."},
            {"role": "user", "content": text}]
    try:
        reply, tool_log = llm.run_with_tools(msgs, TOOLS, _executor(seller["id"]), model=config.LLM_FAST_MODEL)
    except llm.LLMError as e:
        log.error("assistant LLM failed: %s", e)
        done = [t["result"]["say"] for t in e.tool_log if t.get("result", {}).get("say")]
        return {"say": " ".join(done) or "Sorry, Didi could not hear that properly. Please try again.",
                "actions": [t["tool"] for t in e.tool_log]}
    return {"say": reply or "Sorry, please say that again.", "actions": [t["tool"] for t in tool_log],
            "results": [json.loads(json.dumps(t["result"], default=str)) for t in tool_log]}

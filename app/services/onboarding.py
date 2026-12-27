"""Her first conversation with Didi: setting up the shop by talking, not filling forms.

Built for speed: the code runs the conversation (which question comes next, what counts as done) and
the fast model (no hidden thinking, ~0.3 s) only pulls the answer to the current question out of what
she said, into a fixed shape. Code then checks it and saves it through the same tools the phone agent
uses, so the live checklist on screen fills in while she talks. A turn is one quick model call.
"""
import json
import logging
import re

from .. import config
from . import llm, speech
from .assistant import _executor

log = logging.getLogger("didi.onboarding")

LANG_CODES = {"Hindi": "hi-IN", "English": "en-IN", "Bengali": "bn-IN", "Gujarati": "gu-IN", "Kannada": "kn-IN",
              "Malayalam": "ml-IN", "Marathi": "mr-IN", "Odia": "od-IN", "Punjabi": "pa-IN", "Tamil": "ta-IN",
              "Telugu": "te-IN"}

QUESTIONS = {
    "products": "Tell me what you make: the pack size, its price, and how many days it stays good.",
    "more": "Anything else? Another pack size or another product? If not, just say no.",
    "upi_id": "What is your UPI id, for customers to pay you? It looks like name@bank.",
    "delivery_note": "Do customers pick up from your home, or do you deliver? And where?",
    "call_time": "What time should I call you every morning? Any time between 5 and 11.",
    "fssai_number": "Last question: do you have an FSSAI number? If not, that is fine.",
}
OPENING = "Namaste {name}! I am Didi, your business helper. Let us set up your shop together, it takes 5 minutes. "
DONE_SAY = "Your shop is ready, {name}! Tomorrow morning I will call you with your day's work."
NOTED = {"upi_id": "I have noted your UPI id: {v}.", "delivery_note": "I have noted how customers get your food.",
         "call_time": "I will call you every morning at {v}.", "fssai_number": "I have noted your FSSAI number."}
PLACEHOLDER = re.compile(r"\b(unknown|unspecified|unnamed|product|item|same|none|n/?a)\b", re.I)
UPI_RE = re.compile(r"[A-Za-z0-9._-]{2,}@[A-Za-z][A-Za-z0-9]{1,}")

_O = lambda **p: {"type": "object", "properties": p}
_ITEM = _O(product={"type": "string", "description": "what it is, like lemon pickle or papad"},
           pack={"type": "string", "description": "pack size like 250g or 1kg"},
           pack_qty={"type": "number", "description": "pack size in kg: 250g = 0.25"},
           price={"type": "number", "description": "rupees for one pack"},
           min_price={"type": "number", "description": "lowest price she accepts, only if she said it"},
           shelf_life_days={"type": "integer", "description": "days it stays good: 2 months = 60, 6 months = 180, 1 year = 365"})
EXTRACT = {
    "products": ("Products, pack sizes and prices she mentioned now or just before. Leave a field empty if she "
                 "did not say it; never guess. no_more = true if she says there is nothing else.",
                 _O(items={"type": "array", "items": _ITEM}, no_more={"type": "boolean"})),
    "upi_id": ("Her UPI id written as name@bank. Turn 'rehan at canara' into rehan@canara; join spelled letters "
               "('R E H double A N' = rehaan). Empty if she did not give one.", _O(value={"type": "string"})),
    "delivery_note": ("How customers get the food: pickup from her home, or delivery and to where. Short.",
                      _O(value={"type": "string"})),
    "call_time": ("Morning call time she wants, as HH:MM in 24-hour time.", _O(value={"type": "string"})),
    "fssai_number": ("Her FSSAI registration number, or has_none = true if she says she does not have one.",
                     _O(value={"type": "string"}, has_none={"type": "boolean"})),
}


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


def _flag(conn, sid, what):
    return bool(conn.execute("SELECT 1 FROM events WHERE seller_id=? AND kind='setup' AND text=?", (sid, what)).fetchone())


def _set_flag(conn, sid, what):
    from ..db import now_iso
    conn.execute("INSERT INTO events(seller_id, kind, text, created_at) VALUES (?, 'setup', ?, ?)", (sid, what, now_iso()))
    conn.commit()


def next_step(conn, sid) -> str | None:
    by = {x["key"]: x for x in checklist(conn, sid)["steps"]}
    if not by["products"]["done"]:
        return "products"
    if not _flag(conn, sid, "products_done"):
        return "more"
    for k in ("upi_id", "delivery_note", "call_time"):
        if not by[k]["done"]:
            return k
    if not by["fssai_number"]["done"] and not _flag(conn, sid, "fssai_none"):
        return "fssai_number"
    return None


def _say(text: str, seller: dict) -> str:
    lang = LANG_CODES.get(seller["language"], "hi-IN")
    return text if lang == "en-IN" else speech.translate(text, lang)


def opening(seller: dict) -> str:
    return _say(OPENING.format(name=seller["name"]) + QUESTIONS["products"], seller)


FIX = {"answers_question": {"type": "boolean", "description": "false if her words do not answer Didi's question "
                             "(she is correcting an earlier answer, or talking about something else)"},
       "fix_upi_id": {"type": "string", "description": "only if she is correcting her saved UPI id: the full corrected "
                      "id, built from the saved one and her correction ('it is double A N' turns rehan@x into rehaan@x)"}}


ALL = _O(items={"type": "array", "items": _ITEM,
                "description": "products, pack sizes and prices she mentioned; never guess a missing number"},
         no_more={"type": "boolean", "description": "true only if she says she sells nothing else"},
         upi_id={"type": "string", "description": EXTRACT["upi_id"][0]},
         delivery_note={"type": "string", "description": "how customers get the food (pickup from home / delivery, "
                                                         "where); empty if she did not say"},
         call_time={"type": "string", "description": "the morning call time she asked for, HH:MM 24-hour; empty if "
                                                     "she did not say a time for the call"},
         fssai_number={"type": "string", "description": "her FSSAI number if she said one"},
         no_fssai={"type": "boolean", "description": "true if she says she has no FSSAI number"},
         **FIX)
ALL["required"] = ["items", "no_more", "upi_id", "delivery_note", "call_time", "fssai_number", "no_fssai",
                   "answers_question"]


def _extract(step: str, history: list[dict], saved_upi: str | None, followup: bool) -> dict:
    """One fast, forced call that reads everything she said into a fixed shape: the answer to the
    current question, and anything else she gave in the same breath."""
    mine = [h["text"][:600] for h in history if h["role"] == "seller"]
    mine = mine[-3:] if step == "products" else mine[-2:] if followup else mine[-1:]
    recent = (f"Already saved: UPI id = {saved_upi or 'not yet'}\n"
              f"Didi asked: {QUESTIONS[step]}\n"     # the plain question: Didi's "noted ..." must not be re-read
              + "\n".join(f"Seller: {t}" for t in mine))
    msg = llm.chat([{"role": "system", "content": "You read a home-food seller's answers while her shop is set up. "
                                                   "Fill every field she gave, in this message or across her lines. "
                                                   "Use only what she said; leave the rest empty; never copy words "
                                                   "from Didi's question."},
                    {"role": "user", "content": recent}],
                   tools=[{"type": "function", "function": {"name": "shop_details", "description": "What she said.",
                                                             "parameters": ALL}}],
                   tool_choice={"type": "function", "function": {"name": "shop_details"}},
                   temperature=0, max_tokens=700, model=config.LLM_FAST_MODEL)
    for c in msg.get("tool_calls") or []:
        try:
            return json.loads(c["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            return {}
    return {}


def _heard(value, text: str) -> bool:
    """Was this number really said? (the model must not invent a pack size or a price)"""
    digits = re.sub(r"\D", "", str(value).split(".")[0])
    return bool(digits) and digits in re.sub(r"[^0-9 ]", " ", text).replace(" ", "")


NUMBER_WORDS = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|ek|do|teen|char|paanch|chhe|"
                          r"saat|aath|nau|das|gyarah|half|saade|sawa)\b", re.I)


UPI_STOP = {"is", "my", "id", "upi", "its", "it", "the", "number", "no", "mera", "meri", "hai", "and", "payments", "pay"}


def spoken_upi(text: str, loose: bool = False) -> str | None:
    """A UPI id from how people say it: 'R E H double A N at the rate Canara' -> rehaan@canara.
    loose: a bare 'at' also means @ (only when she was asked for her UPI id or says 'UPI')."""
    m = UPI_RE.search(text)
    if m:
        return m.group(0).lower()
    t = f" {text.lower()} ".replace("'", "").replace("\u2019", "")
    t = re.sub(r"\bat\s*(the\s*)?rate(\s*of)?\b", " @ ", t)
    t = re.sub(r"@\s*ok\s+([a-z]+)", r"@ok\1", t)                  # "ok axis" -> okaxis
    if loose:
        t = re.sub(r"\bat\b", " @ ", t)
    t = re.sub(r"\bdot\b", " . ", t)
    t = re.sub(r"\bunderscore\b", " _ ", t)
    toks = re.findall(r"[a-z0-9]+|[@._-]", t)
    out, i = "", 0
    prev_letter = False
    while i < len(toks):
        w = toks[i]
        if w in ("double", "triple") and i + 1 < len(toks) and len(toks[i + 1]) == 1:
            w, i = toks[i + 1] * (2 if w == "double" else 3), i + 1
            letter = True
        else:
            letter = len(w) == 1 and w.isalnum()
        sym = w in "@._-"
        glue = not out or sym or out.endswith(("@", ".", "_", "-")) or (letter and prev_letter)
        out += w if glue else " " + w
        prev_letter = letter
        i += 1
    m = re.search(r"(?:([a-z]+) )?([a-z0-9._-]{2,})@([a-z][a-z0-9]{1,})", out)
    if not m:
        return None
    word, local = m.group(1), m.group(2)
    if word and local.isdigit() and word not in UPI_STOP:   # "ram 123 at ybl" -> ram123
        local = word + local
    return f"{local}@{m.group(3)}"


def spelled(text: str) -> str:
    """The longest run of spelled-out letters: 'it's double A N' -> 'aan'."""
    toks = re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))
    runs, cur, i = [], "", 0
    while i < len(toks):
        w = toks[i]
        if w in ("double", "triple") and i + 1 < len(toks) and len(toks[i + 1]) == 1:
            cur += toks[i + 1] * (2 if w == "double" else 3); i += 2; continue
        if len(w) == 1 and w not in ("i",) or (len(w) == 1 and cur):
            cur += w
        else:
            runs.append(cur); cur = ""
        i += 1
    runs.append(cur)
    return max(runs, key=len)


def partial_upi_fix(current: str, text: str) -> str | None:
    """Her correction of part of a saved UPI id, done in code: the letters she spells replace the end of the
    name from where they start ('rehan' + 'aan' -> 'rehaan'), or a spoken name close to it replaces it."""
    local, bank = current.split("@")
    run = spelled(text)
    if len(run) >= 2:
        if run in local:
            return None                                  # already right ("rehaan" + "double A N")
        pos = local.rfind(run[0])
        new = local[:pos] + run if pos >= 0 else None
    else:
        import difflib
        words = [w for w in re.findall(r"[a-z0-9._]{3,}", text.lower()) if w not in UPI_STOP]
        close = difflib.get_close_matches(local, words, n=1, cutoff=0.75)
        new = close[0] if close else None
    return f"{new}@{bank}" if new and new != local else None


def _grams(pack: str) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kilo|kgs|g|gm|gms|gram|grams|ml|l|litre|liter)?\b", pack.lower())
    if not m:
        return None
    n = float(m.group(1))
    return round(n * 1000 if m.group(2) in ("kg", "kilo", "kgs", "l", "litre", "liter") else n)


def turn(conn, seller: dict, history: list[dict]) -> dict:
    """history: [{"role": "didi"|"seller", "text": ...}] -> Didi's next line, what was saved, done?"""
    sid = seller["id"]
    execute = _executor(sid, allowed={"add_product", "update_profile"})
    said = next((h["text"] for h in reversed(history) if h["role"] == "seller"), "")
    last_didi = next((h["text"] for h in reversed(history) if h["role"] == "didi"), "")
    mine = [h["text"] for h in history if h["role"] == "seller"]
    first = next_step(conn, sid)
    # after "anything else?" only her latest answer counts; after a follow-up ("how many days?") the one before too
    followup = first == "more" and not last_didi.strip().endswith(_say(QUESTIONS["more"], seller).strip())
    heard = " ".join(mine[-3:] if first == "products" else mine[-2:] if followup else mine[-1:])
    saved, lines, ask, fixed = [], [], None, False

    def upi_now():
        return checklist(conn, sid)["seller"]["upi_id"]

    def save(tool, args, line=None):
        r = execute(tool, args)
        saved.append({"tool": tool, "ok": r.get("ok"), "say": r.get("say")})
        lines.append((line or r.get("say", "")) if r.get("ok") else r.get("say", "That did not work."))
        return r.get("ok")

    def set_upi(value):
        nonlocal fixed
        old = upi_now()
        if value == old:
            lines.append(f"Yes, your UPI id is {value}.")       # she said it again: confirm, don't say "sorry"
            return False
        fixed = bool(old) and first != "upi_id"
        verb = "corrected" if old else "noted"
        return save("update_profile", {"field": "upi_id", "value": value}, f"I have {verb} your UPI id: {value}.")

    # a UPI id said at any point (a new one or a correction) is read in code, spelled letters and all
    upi = spoken_upi(said, loose=first == "upi_id" or "upi" in said.lower())
    if upi:
        set_upi(upi)
    elif upi_now() and (len(said.split()) <= 8 or "upi" in said.lower()):
        fixed_id = partial_upi_fix(upi_now(), said)     # "it's double A N": rehan@canara -> rehaan@canara
        if fixed_id:
            set_upi(fixed_id)
            upi = fixed_id
    low = said.lower()

    def mentioned(value: str) -> bool:                   # a free-text answer to another question must be in her words
        if re.search(r"[\u0900-\u0DFF]", said):          # Indian script: the value may come back translated
            return True
        return any(w in low for w in re.findall(r"[^\W\d_]{4,}", value.lower()))

    def answer(step):
        nonlocal ask
        try:
            got = _extract(step, history, upi_now(), followup)
        except llm.LLMError as e:
            log.error("setup extract failed: %s", e)
            got = {}
        fix = (got.get("fix_upi_id") or "").strip().lower().replace(" ", "")
        old_upi = upi_now() or ""
        if (not upi and fix and UPI_RE.fullmatch(fix) and old_upi and fix.split("@")[1] == old_upi.split("@")[1]
                and (fix != old_upi or got.get("answers_question") is False)):   # a correction keeps the bank she gave
            set_upi(fix)
            return                                         # she was correcting, not answering: ask again below
        # products
        have = {(p["name"].lower(), _grams(p["label"]), round(float(p["price"])))
                for p in checklist(conn, sid)["steps"][2]["value"]}
        for it in got.get("items") or []:
            name, pack, price = (it.get("product") or "").strip(), (it.get("pack") or "").strip(), it.get("price")
            if not name or PLACEHOLDER.search(name) or re.search(r"\d", name):   # "also 500 gram": the last product
                last = conn.execute("SELECT name FROM products WHERE seller_id=? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
                name = last[0] if last else ""
            if not name or (got.get("no_more") and not (pack and price)):
                continue
            if not it.get("shelf_life_days"):              # another pack of a product she already has
                row = conn.execute("SELECT shelf_life_days FROM products WHERE seller_id=? AND lower(name)=lower(?)",
                                   (sid, name)).fetchone()
                if row and row[0]:
                    it["shelf_life_days"] = row[0]
            if not pack or not _heard(pack, heard) or not price or not _heard(price, heard):
                ask = f"For {name}, tell me the pack size and its price."
                continue
            if (name.lower(), _grams(pack), round(float(price))) in have:
                continue                                   # already saved earlier ("250g" = "250 grams")
            if not it.get("shelf_life_days"):
                if got.get("no_more"):
                    continue                               # "that's all": drop the half-told pack
                ask = f"How many days does {name} stay good?"
                continue
            qty = it.get("pack_qty") or (_grams(pack) or 0) / 1000
            save("add_product", {"product": name, "pack": pack, "pack_qty": qty, "price": price,
                                 "min_price": it.get("min_price") or price, "shelf_life_days": it["shelf_life_days"]},
                 f"I have noted {name}, {pack}, {price:g} rupees.")
        if not upi and step == "upi_id" or "upi" in low and not upi:
            v = (got.get("upi_id") or "").strip().lower().replace(" ", "")
            if v and UPI_RE.fullmatch(v):
                set_upi(v)
            elif v and step == "upi_id":
                ask = "A UPI id looks like name@bank. " + QUESTIONS["upi_id"].split("?")[0] + "?"
        v = (got.get("delivery_note") or "").strip()
        if v and (step == "delivery_note" and got.get("answers_question") is not False or mentioned(v)):
            save("update_profile", {"field": "delivery_note", "value": v}, NOTED["delivery_note"])
        v = (got.get("call_time") or "").strip()
        time_said = re.search(r"\d", said) or NUMBER_WORDS.search(said)
        if v and time_said and (step == "call_time" or re.search(r"call|morning|subah|baje|\bam\b|a\.m|phone|सुबह|बजे|फोन|कॉल", low)):
            if save("update_profile", {"field": "call_time", "value": v}, "call_time"):
                lines[-1] = NOTED["call_time"].format(v=checklist(conn, sid)["seller"]["call_time"])
        fssai_said = step == "fssai_number" or re.search(r"fs+a+i|fa+s+a+i|fssai|licen[cs]e|लाइसेंस", low)
        num = re.search(r"\d{10,}", (got.get("fssai_number") or "").replace(" ", ""))
        if num and fssai_said and _heard(num.group(0), said):
            save("update_profile", {"field": "fssai_number", "value": num.group(0)}, NOTED["fssai_number"])
        elif fssai_said and (got.get("no_fssai") or step == "fssai_number" and got.get("answers_question")
                             and not re.search(r"\d{6}", said)):
            if not _flag(conn, sid, "fssai_none"):
                _set_flag(conn, sid, "fssai_none")
                lines.append("That is fine, I will remind you later.")
        # done with products: she said so, or she went on to her other details
        if checklist(conn, sid)["steps"][2]["done"] and not ask and not _flag(conn, sid, "products_done"):
            moved_on = any(x["tool"] == "update_profile" and x["ok"] for x in saved) or _flag(conn, sid, "fssai_none")
            if (step == "more" and got.get("no_more") and not any(x["ok"] and x["tool"] == "add_product" for x in saved)) \
                    or moved_on or (step == "more" and not got.get("items")):
                _set_flag(conn, sid, "products_done")

    rest = re.sub(r"\b(my|upi|id|is|its|it|the|at|rate|double|triple|dot|mera|hai|[a-z])\b|[^\w\s]", " ", low)
    only_upi = upi and not re.search(r"\d", rest.replace(upi.split("@")[0], "")) and len(rest.split()) <= 3
    if first and not only_upi:                           # a message that was only her UPI id needs no model
        answer(first)

    nxt = next_step(conn, sid)
    if ask:
        pass
    elif nxt is None:
        ask = DONE_SAY.format(name=seller["name"])
    elif nxt == first and not any(s["ok"] for s in saved) and not fixed and not lines:
        spelling = re.search(r"\b(double|triple)\b|\b[a-z]\s+[a-z]\b", said.lower())
        if spelling and upi_now():                      # spelling something out again: read her UPI id back
            ask = f"Your UPI id is {upi_now()}. If that is wrong, say the full id again. " + QUESTIONS[nxt]
        else:
            ask = "Sorry, I did not catch that. " + QUESTIONS[nxt]
    else:
        ask = QUESTIONS[nxt]
    # the question is translated on its own so it comes from the cache; only the "noted ..." part is new
    head = _say(" ".join(lines), seller) if lines else ""
    parts = [p for p in (head, _say(ask, seller)) if p]
    return {"say": " ".join(parts), "parts": parts, "done": nxt is None, "saved": saved}


def warm_translations() -> None:
    """Translate the fixed questions into every language once at start-up (the host forgets its cache on
    restart), so a setup turn in Hindi or Tamil never waits for these."""
    for lang in LANG_CODES.values():
        if lang == "en-IN":
            continue
        for text in [*QUESTIONS.values(), "Sorry, I did not catch that.", "That is fine, I will remind you later."]:
            try:
                speech.translate(text, lang)
            except Exception as e:                       # warming is best effort
                log.warning("warm %s failed: %s", lang, e)
                return
    # Didi's voice for the fixed lines, in the two most used languages (the host's disk is wiped on restart)
    fixed = [*QUESTIONS.values(), "That is fine, I will remind you later.", "I have noted how customers get your food.",
             "I have noted your FSSAI number.", "Sorry, I did not catch that."]
    for lang in ("en-IN", "hi-IN"):
        for text in fixed:
            speech.tts(text if lang == "en-IN" else speech.translate(text, lang), lang)

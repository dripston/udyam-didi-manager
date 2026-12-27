"""Government scheme finder: which schemes she can apply for, and why not the others.

Schemes are data, not code paths. Each rule is (rule id, profile field, operator, value), taken
from the official guidelines and dated, so a rule can be checked and updated on its own.
The language model never decides eligibility: evaluate() does, and Didi only explains the result.
A field that is not known yet is never guessed: Didi asks for it, one question at a time.
Final eligibility is always the bank's or the department's decision; Didi says so.
"""
import json
import operator
import re

from ..db import log_event, now_iso, row
from . import BusinessRuleError

RULES_VERSION = "2026-12"
VERIFIED = "2026-12-20"

VISHWAKARMA_TRADES = ["carpenter", "boat maker", "armourer", "blacksmith", "hammer and tool kit maker", "locksmith",
                      "goldsmith", "potter", "sculptor", "cobbler", "mason", "basket and mat maker", "doll and toy maker",
                      "barber", "garland maker", "washerman", "tailor", "fishing net maker"]

SCHEMES = [
    {"id": "PMFME", "name": "PM Formalisation of Micro Food Processing Enterprises (PMFME)", "short": "PMFME",
     "gist": "35 percent subsidy on a loan for machines or a better kitchen",
     "subsidy_pct": 35, "collateral_free": False, "source": "pmfme.mofpi.gov.in",
     "benefit": "35 percent subsidy on a bank loan for machines or a better kitchen, up to 10 lakh rupees; "
                "SHG members can also get 40,000 rupees seed capital",
     "apply": "apply on the PMFME portal with the help of the district resource person, or at a CSC",
     "rules": [("PMFME-1", "age", ">=", 18), ("PMFME-2", "food_processing", "==", True),
               ("PMFME-3", "workers", "<", 10)]},
    {"id": "PMEGP", "name": "Prime Minister's Employment Generation Programme (PMEGP)",
     "short": "PMEGP", "gist": "35 percent subsidy to start a new unit",
     "subsidy_pct": 35, "collateral_free": False, "source": "kviconline.gov.in",
     "benefit": "35 percent subsidy for a rural woman starting a new unit, on a project up to 50 lakh rupees",
     "apply": "apply online on the KVIC PMEGP portal; a bank then checks the project",
     "rules": [("PMEGP-1", "age", ">=", 18), ("PMEGP-2", "new_unit", "==", True),
               ("PMEGP-3", "project_cost", "<=", 5_000_000)]},
    {"id": "MUDRA", "name": "Pradhan Mantri Mudra Yojana", "subsidy_pct": 0, "collateral_free": True,
     "short": "Mudra loan", "gist": "a loan up to 10 lakh rupees without any guarantee",
     "source": "mudra.org.in",
     "benefit": "a loan without any guarantee or collateral: Shishu up to 50,000, Kishore up to 5 lakh, "
                "Tarun up to 10 lakh rupees",
     "apply": "ask at any bank branch for a Mudra loan, or apply on the Jan Samarth portal",
     "rules": [("MUDRA-1", "non_farm", "==", True), ("MUDRA-2", "loan_default", "==", False),
               ("MUDRA-3", "loan_need", "<=", 1_000_000)]},
    {"id": "STANDUP", "name": "Stand-Up India", "subsidy_pct": 0, "collateral_free": False,
     "short": "Stand-Up India", "gist": "a bank loan from 10 lakh rupees for a first new business",
     "source": "standupmitra.in",
     "benefit": "a bank loan between 10 lakh and 1 crore rupees for a woman's first new business",
     "apply": "apply on the Stand-Up Mitra portal or at a bank branch",
     "rules": [("STANDUP-1", "woman", "==", True), ("STANDUP-2", "age", ">=", 18),
               ("STANDUP-3", "new_unit", "==", True), ("STANDUP-4", "loan_need", ">=", 1_000_000)]},
    {"id": "NRLM", "name": "DAY-NRLM self-help group bank linkage", "subsidy_pct": 0, "collateral_free": True,
     "short": "the SHG bank loan", "gist": "a cheaper loan through your self-help group",
     "source": "aajeevika.gov.in",
     "benefit": "a loan through your self-help group with lower interest, without collateral",
     "apply": "ask your SHG leader or the block NRLM office for bank linkage",
     "rules": [("NRLM-1", "shg_months", ">=", 6)]},
    {"id": "UDYOGINI", "name": "Udyogini (Karnataka State Women's Development Corporation)",
     "short": "Udyogini", "gist": "a loan of 1 to 3 lakh rupees with 30 to 50 percent subsidy",
     "subsidy_pct": 30, "collateral_free": False, "source": "kswdc.karnataka.gov.in",
     "benefit": "a loan of 1 to 3 lakh rupees with 30 to 50 percent subsidy",
     "apply": "apply at the district office of the Karnataka State Women's Development Corporation",
     "rules": [("UDY-1", "state", "==", "Karnataka"), ("UDY-2", "woman", "==", True), ("UDY-3", "age", ">=", 18),
               ("UDY-4", "age", "<=", 55), ("UDY-5", "family_income", "<=", 150_000)]},
    {"id": "VISHWAKARMA", "name": "PM Vishwakarma", "subsidy_pct": 0, "collateral_free": True,
     "short": "PM Vishwakarma", "gist": "a loan at 5 percent and a toolkit for traditional crafts",
     "source": "pmvishwakarma.gov.in",
     "benefit": "1 lakh plus 2 lakh rupees of loan at 5 percent interest and a 15,000 rupee toolkit",
     "apply": "register at a CSC with Aadhaar",
     "rules": [("VISH-1", "age", ">=", 18), ("VISH-2", "trade", "in", VISHWAKARMA_TRADES)]},
]

OPS = {">=": operator.ge, "<=": operator.le, "<": operator.lt, ">": operator.gt, "==": operator.eq,
       "in": lambda a, b: a in b}

# Why a rule failed, in words she understands.
REASONS = {
    "PMFME-1": "you must be at least 18", "PMFME-2": "it is only for food processing units",
    "PMFME-3": "it is for units with fewer than 10 workers",
    "PMEGP-1": "you must be at least 18", "PMEGP-2": "it is only for starting a new unit, not an existing one",
    "PMEGP-3": "the project must be under 50 lakh rupees",
    "MUDRA-1": "it is for non-farm businesses", "MUDRA-2": "it is not given after an unpaid loan",
    "MUDRA-3": "Mudra loans go up to 10 lakh rupees",
    "STANDUP-1": "it is for women and SC or ST entrepreneurs", "STANDUP-2": "you must be at least 18",
    "STANDUP-3": "it is only for a first, new business", "STANDUP-4": "the smallest Stand-Up India loan is 10 lakh rupees",
    "NRLM-1": "you must be in a self-help group for at least 6 months",
    "UDY-1": "it is only for women living in Karnataka", "UDY-2": "it is only for women", "UDY-3": "you must be at least 18",
    "UDY-4": "it is for women up to 55 years of age", "UDY-5": "family income must be under 1.5 lakh rupees a year",
    "VISH-1": "you must be at least 18",
    "VISH-2": "it is only for 18 traditional crafts like tailoring and pottery, not food making",
}

# Questions Didi asks for a missing field (one per turn), and how the app shows the field.
FIELDS = {
    "age": {"q": "How old are you?", "kind": "number"},
    "state": {"q": "Which state do you live in?", "kind": "state"},
    "shg_months": {"q": "Are you in a self-help group? If yes, for how many months?", "kind": "months"},
    "workers": {"q": "How many people work in your food business, including you?", "kind": "number"},
    "new_unit": {"q": "Is this a new business you are starting? Say yes, or no if you already run it.", "kind": "yesno"},
    "loan_need": {"q": "How much loan do you need, roughly?", "kind": "money"},
    "project_cost": {"q": "What is the total cost of what you want to buy or build?", "kind": "money"},
    "loan_default": {"q": "Do you have any old loan that is still unpaid?", "kind": "yesno"},
    "family_income": {"q": "What is your family's total income in a year, roughly?", "kind": "money"},
}
# Known from the shop itself: every seller is a woman running a home food (non-farm) unit.
SHOP_FACTS = {"woman": True, "food_processing": True, "non_farm": True, "trade": "food processing"}
ASK_ORDER = ["age", "state", "shg_months", "workers", "new_unit", "loan_need", "project_cost", "loan_default",
             "family_income"]
STATES = ["Andhra Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
          "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Odisha", "Punjab", "Rajasthan",
          "Tamil Nadu", "Telangana", "Uttar Pradesh", "Uttarakhand", "West Bengal"]


def evaluate(profile: dict) -> list[dict]:
    out = []
    for sc in SCHEMES:
        failed, unknown = [], []
        for rid, field, op, value in sc["rules"]:
            if profile.get(field) is None:
                if field not in unknown:
                    unknown.append(field)                    # Didi asks this, one question per turn
            elif not OPS[op](profile[field], value):
                failed.append(rid)                           # the reason she is told
        out.append({"scheme": sc["id"], "name": sc["name"], "eligible": not failed and not unknown,
                    "failed_rules": failed, "reasons": [REASONS[r] for r in failed], "missing": unknown,
                    "subsidy_pct": sc["subsidy_pct"], "collateral_free": sc["collateral_free"],
                    "benefit": sc["benefit"], "apply": sc["apply"], "source": sc["source"],
                    "short": sc["short"], "gist": sc["gist"],
                    "rules_version": RULES_VERSION})
    # eligible first, then "maybe" (only details missing), then the ones that failed a rule
    return sorted(out, key=lambda r: (not r["eligible"], bool(r["failed_rules"]),
                                      -r["subsidy_pct"], not r["collateral_free"], len(r["failed_rules"])))


def next_question(results: list[dict]) -> str | None:
    """The first field still unknown for a scheme that has not already failed."""
    open_fields = {f for r in results if not r["failed_rules"] for f in r["missing"]}
    return next((f for f in ASK_ORDER if f in open_fields), None)


# ---------- reading answers (spoken or typed) ----------

YES = re.compile(r"^(yes|haan|ha|han|hanji|ji|ho|houdu|haudu|aamaam|avunu|ya|yeah|true|1|new|naya|nayi|shuru)\b", re.I)
NO = re.compile(r"^(no|nahi|nahin|na|illa|ledu|false|0|old|purana|purani|existing|already|chal raha)\b", re.I)


def parse_money(v) -> int | None:
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).lower().replace(",", "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    n = float(m.group(1))
    if re.search(r"crore|karod|cr\b", s):
        n *= 10_000_000
    elif re.search(r"lakh|lac|lakhs|l\b", s):
        n *= 100_000
    elif re.search(r"hazaar|hazar|thousand|k\b", s):
        n *= 1000
    return int(n)


def parse(field: str, value) -> object:
    if field not in FIELDS:
        raise BusinessRuleError("That detail is not used for schemes.")
    kind = FIELDS[field]["kind"]
    s = str(value).strip()
    if kind == "yesno":
        if isinstance(value, bool):
            return value
        if YES.search(s):
            return True
        if NO.search(s):
            return False
        raise BusinessRuleError("Please answer yes or no.")
    if kind == "state":
        low = s.lower().replace("karnatak ", "karnataka ")
        hit = next((st for st in STATES if st.lower() in low or low in st.lower()), None)
        if not hit or len(low) < 3:
            raise BusinessRuleError("Which state? Say the name, like Karnataka or Maharashtra.")
        return hit
    if kind == "money":
        n = parse_money(value)
        if n is None:
            raise BusinessRuleError("Say an amount, like 2 lakh.")
        return n
    if kind == "months":
        if isinstance(value, (int, float)):
            return int(value)
        if NO.search(s):
            return 0
        m = re.search(r"(\d+(?:\.\d+)?)", s)
        if not m:
            raise BusinessRuleError("For how many months, or years, have you been in the group?")
        n = float(m.group(1))
        return int(n * 12) if re.search(r"year|saal|sal|varsh|baras", s.lower()) else int(n)
    m = re.search(r"\d+", s)                              # plain number
    if not m:
        raise BusinessRuleError("Say a number.")
    n = int(m.group(0))
    if field == "age" and not 14 <= n <= 100:
        raise BusinessRuleError("Please say your age again.")
    return n


# ---------- storage ----------

def profile(conn, seller_id: str) -> dict:
    r = row(conn.execute("SELECT data FROM scheme_profiles WHERE seller_id=?", (seller_id,)))
    return {**SHOP_FACTS, **(json.loads(r["data"]) if r else {})}


def save_answer(conn, seller_id: str, field: str, value) -> object:
    v = parse(field, value)
    r = row(conn.execute("SELECT data FROM scheme_profiles WHERE seller_id=?", (seller_id,)))
    data = json.loads(r["data"]) if r else {}
    data[field] = v
    conn.execute("INSERT INTO scheme_profiles (seller_id, data, updated_at) VALUES (?,?,?) ON CONFLICT(seller_id) "
                 "DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                 (seller_id, json.dumps(data), now_iso()))
    return v


def check(conn, seller_id: str) -> dict:
    """Evaluate, store the results and return everything the app and the call need."""
    p = profile(conn, seller_id)
    results = evaluate(p)
    ts = now_iso()
    for r in results:
        conn.execute("INSERT INTO scheme_results (seller_id, scheme_id, eligible, failed_rules, missing, rules_version, "
                     "checked_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(seller_id, scheme_id) DO UPDATE SET "
                     "eligible=excluded.eligible, failed_rules=excluded.failed_rules, missing=excluded.missing, "
                     "rules_version=excluded.rules_version, checked_at=excluded.checked_at",
                     (seller_id, r["scheme"], int(r["eligible"]), json.dumps(r["failed_rules"]),
                      json.dumps(r["missing"]), RULES_VERSION, ts))
    nxt = next_question(results)
    return {"profile": {k: v for k, v in p.items() if k in FIELDS}, "results": results,
            "eligible": [r for r in results if r["eligible"]],
            "next_field": nxt, "next_question": FIELDS[nxt]["q"] if nxt else None,
            "fields": {k: {"question": f["q"], "kind": f["kind"]} for k, f in FIELDS.items()},
            "rules_version": RULES_VERSION, "verified": VERIFIED}


def explain(state: dict) -> str:
    """What Didi says: the next question, or the best two schemes."""
    if state["next_question"]:
        return state["next_question"]
    good = state["eligible"]
    if not good:
        r = next((r for r in state["results"] if r["reasons"]), None)
        return ("From what you told me, none of the 7 schemes fits right now"
                + (f". For example {r['short']}: {r['reasons'][0]}." if r else "."))
    top = good[:2]
    say = f"You can apply for {len(good)} of the 7 government schemes. "
    say += "The best are " if len(top) == 2 else "The best is "
    say += " and ".join(f"{s['short']}, {s['gist']}" for s in top) + "."
    say += " How to apply is written on each card. The bank or department makes the final decision."
    return say

def answer_and_check(conn, seller_id: str, field: str | None = None, value=None) -> dict:
    if field and value not in (None, ""):
        v = save_answer(conn, seller_id, field, value)
        log_event(conn, seller_id, "schemes", f"Scheme profile: {field} = {v}.")
    st = check(conn, seller_id)
    st["say"] = explain(st)
    return st

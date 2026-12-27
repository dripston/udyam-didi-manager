"""FSSAI registration assistant: from "I have no food licence" to a saved 14-digit number.

A home food business with turnover up to Rs 12 lakh a year needs FSSAI *basic registration*:
Form A on the FoSCoS portal, Rs 100 per year. Above that a State licence is needed; Didi explains
and hands over, she does not pretend to do it. One application per seller, moving forward one step
at a time. Didi never submits anything for her and never asks for Aadhaar or OTPs: the copy sheet
lets her (or a CSC operator) fill Form A in a few minutes.
"""
import json
import re
from datetime import date, timedelta

from ..db import log_event, now_iso, row, rows, today
from . import BusinessRuleError, inventory, orders, schemes

BASIC_LIMIT = 1_200_000                     # annual turnover up to Rs 12 lakh -> basic registration
FEE_PER_YEAR = 100
STEPS = ["not_started", "collecting", "documents_ready", "applied", "registered"]
DOCUMENTS = ["photo", "identity_proof", "kitchen_address_proof", "product_list"]
DOC_NAMES = {"photo": "a passport-size photo", "identity_proof": "an identity proof such as a voter ID or ration card",
             "kitchen_address_proof": "an address proof of your kitchen, like an electricity bill",
             "product_list": "the list of foods you make"}
REMIND_DAYS = 7
PORTAL = "foscos.fssai.gov.in"


def registration_type(turnover: int) -> str:
    return "basic" if turnover <= BASIC_LIMIT else "state_licence"


def application(conn, seller_id: str) -> dict:
    s = orders.seller(conn, seller_id)
    a = row(conn.execute("SELECT * FROM fssai_applications WHERE seller_id=?", (seller_id,)))
    if not a:
        status = "registered" if s.get("fssai_number") else "not_started"
        conn.execute("INSERT INTO fssai_applications (seller_id, status, documents, updated_at) VALUES (?,?,?,?)",
                     (seller_id, status, "{}", now_iso()))
        a = row(conn.execute("SELECT * FROM fssai_applications WHERE seller_id=?", (seller_id,)))
    if s.get("fssai_number") and a["status"] != "registered":     # number typed in Settings
        conn.execute("UPDATE fssai_applications SET status='registered', updated_at=? WHERE seller_id=?",
                     (now_iso(), seller_id))
        a["status"] = "registered"
    a["documents"] = json.loads(a["documents"] or "{}")
    a["number"] = s.get("fssai_number")
    return a


def _set(conn, seller_id: str, **cols) -> None:
    cols["updated_at"] = now_iso()
    conn.execute(f"UPDATE fssai_applications SET {', '.join(k + '=?' for k in cols)} WHERE seller_id=?",
                 (*cols.values(), seller_id))


def set_turnover(conn, seller_id: str, turnover) -> dict:
    a = application(conn, seller_id)
    n = schemes.parse_money(turnover)
    if n is None or n <= 0:
        raise BusinessRuleError("Say your sales in a year, like 3 lakh.")
    kind = registration_type(n)
    status = a["status"] if a["status"] in ("applied", "registered") else "collecting"
    _set(conn, seller_id, turnover=n, reg_type=kind, status=status)
    log_event(conn, seller_id, "fssai", f"FSSAI: turnover {n}, needs {kind.replace('_', ' ')}.")
    return application(conn, seller_id)


def mark_document(conn, seller_id: str, doc: str, have: bool = True) -> dict:
    a = application(conn, seller_id)
    if doc not in DOCUMENTS:
        raise BusinessRuleError("Documents are: photo, identity proof, kitchen address proof and product list.")
    if not a.get("reg_type"):
        raise BusinessRuleError("First tell me your sales in a year, so I know which registration you need.")
    docs = {**a["documents"], doc: bool(have)}
    status = a["status"]
    if status in ("not_started", "collecting", "documents_ready"):
        status = "documents_ready" if all(docs.get(d) for d in DOCUMENTS) else "collecting"
    _set(conn, seller_id, documents=json.dumps(docs), status=status)
    return application(conn, seller_id)


def advance(conn, seller_id: str, status: str, number: str | None = None) -> dict:
    a = application(conn, seller_id)
    if status not in STEPS:
        raise BusinessRuleError("Unknown step.")
    if status == a["status"] and status != "registered":
        return a
    if STEPS.index(status) < STEPS.index(a["status"]):
        raise BusinessRuleError("That step is already done.")
    if status == "applied" and a["status"] != "documents_ready":
        missing = [DOC_NAMES[d] for d in DOCUMENTS if not a["documents"].get(d)]
        raise BusinessRuleError("Before applying you need " + ", ".join(missing) + "." if missing
                                else "First tell me your sales in a year.")
    if status == "registered":
        digits = re.sub(r"\D", "", number or "")
        if not re.fullmatch(r"\d{14}", digits):
            raise BusinessRuleError("An FSSAI number has 14 digits. Please read it once more.")
        conn.execute("UPDATE sellers SET fssai_number=? WHERE id=?", (digits, seller_id))
    extra = {"applied_on": today().isoformat()} if status == "applied" else {}
    _set(conn, seller_id, status=status, **extra)
    log_event(conn, seller_id, "fssai", f"FSSAI application: {status}.")
    return application(conn, seller_id)


def form_a_sheet(conn, seller_id: str) -> list[dict]:
    """Each Form A field with the value Didi already knows, so the form takes minutes to fill."""
    s = orders.seller(conn, seller_id)
    a = application(conn, seller_id)
    prods = [p["name"] for p in inventory.products(conn, seller_id)]
    blank = "(to fill)"
    return [
        {"field": "Kind of business", "value": "Manufacturer: home-based food business (petty food manufacturer)"},
        {"field": "Name of applicant", "value": s["name"]},
        {"field": "Mobile number", "value": s["phone"]},
        {"field": "Address of premises (kitchen)", "value": s.get("village") or blank},
        {"field": "Food products", "value": ", ".join(prods) or blank},
        {"field": "Category", "value": "Pickles, papad, spices and condiments (dry, non-perishable)"},
        {"field": "Expected annual turnover", "value": f"Rs {a['turnover']:,}" if a.get("turnover") else blank},
        {"field": "Registration type", "value": "Basic registration (Form A)" if a.get("reg_type") != "state_licence"
         else "State licence (Form B), not basic registration"},
        {"field": "Years and fee", "value": f"1 to 5 years, Rs {FEE_PER_YEAR} per year"},
        {"field": "Documents to upload", "value": "Photo, identity proof, kitchen address proof"},
        {"field": "Where to apply", "value": f"{PORTAL} (or at a CSC)"},
    ]


def state(conn, seller_id: str) -> dict:
    a = application(conn, seller_id)
    return {**a, "steps": STEPS, "document_list": DOCUMENTS, "basic_limit": BASIC_LIMIT, "fee": FEE_PER_YEAR,
            "portal": PORTAL, "sheet": form_a_sheet(conn, seller_id), "say": explain(a)}


def explain(a: dict) -> str:
    st = a["status"]
    if st == "registered":
        return f"Your FSSAI number {a['number']} is saved. It now prints on your labels and opens the last level."
    if not a.get("reg_type"):
        return ("For your food licence, first tell me: how much do you sell in a year, roughly? Up to 12 lakh "
                "rupees needs only basic registration, 100 rupees a year.")
    if a["reg_type"] == "state_licence":
        return ("Your sales are above 12 lakh rupees, so you need a State food licence, not basic registration. "
                "A CSC or a food safety consultant can apply for it with you on the FoSCoS portal.")
    missing = [DOC_NAMES[d] for d in DOCUMENTS if not a["documents"].get(d)]
    if st == "collecting":
        return "You need basic registration with Form A, 100 rupees a year. Still needed: " + ", ".join(missing) + "."
    if st == "documents_ready":
        return ("All your papers are ready. Open the Form A copy sheet and fill it on the FoSCoS portal or at a CSC, "
                "and pay 100 rupees a year. Then tell me you have applied.")
    if st == "applied":
        return ("You applied on " + date.fromisoformat(a["applied_on"]).strftime("%d %B") +
                ". The number usually comes in about a week. When it comes, read me the 14 digits.")
    return "Do you have an FSSAI food registration number? If not, Didi can help you get one."

def due_reminders(conn) -> list[dict]:
    """Applied but no number yet: one short reminder call every 7 days."""
    cutoff = (today() - timedelta(days=REMIND_DAYS)).isoformat()
    out = []
    for a in rows(conn.execute(
            "SELECT f.seller_id, f.applied_on, f.last_reminder FROM fssai_applications f JOIN sellers s ON s.id=f.seller_id "
            "WHERE f.status='applied' AND s.phone NOT LIKE 'old:%'")):
        last = a["last_reminder"] or a["applied_on"] or ""
        if last and last <= cutoff:
            out.append(a)
    return out


def reminder_note(conn, seller_id: str) -> str:
    a = application(conn, seller_id)
    when = date.fromisoformat(a["applied_on"]).strftime("%d %B") if a.get("applied_on") else "last week"
    return (f"You applied for FSSAI registration on {when}. Has the 14-digit number come by SMS or email? "
            "If yes, read it to me and I will save it. If not, I will ask again next week.")


def mark_reminded(conn, seller_id: str) -> None:
    _set(conn, seller_id, last_reminder=today().isoformat())

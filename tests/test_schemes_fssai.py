"""Scheme finder and FSSAI assistant: rules decide, Didi only explains."""
from fastapi.testclient import TestClient

from app.db import tx
from app.main import app
from app.services import BusinessRuleError, fssai, schemes

H = {"X-Didi-Key": "test-key"}

F1 = {**schemes.SHOP_FACTS, "age": 32, "state": "Karnataka", "shg_months": 24, "workers": 2, "new_unit": False,
      "loan_need": 200_000, "project_cost": 200_000, "loan_default": False, "family_income": 120_000}


def no_licence(sid):
    """The demo shop is already registered; these tests start from a seller without a number."""
    with tx() as conn:
        conn.execute("UPDATE sellers SET fssai_number=NULL WHERE id=?", (sid,))
        conn.execute("DELETE FROM fssai_applications WHERE seller_id=?", (sid,))
    return sid


def by_id(results):
    return {r["scheme"]: r for r in results}


def test_f1_pickle_maker_in_karnataka():
    r = by_id(schemes.evaluate(F1))
    assert {k for k, v in r.items() if v["eligible"]} == {"PMFME", "MUDRA", "NRLM", "UDYOGINI"}
    assert r["VISHWAKARMA"]["failed_rules"] == ["VISH-2"]
    assert "not food making" in r["VISHWAKARMA"]["reasons"][0]
    assert r["PMEGP"]["failed_rules"] == ["PMEGP-2"]          # an existing unit, not a new one
    top = schemes.evaluate(F1)[:2]
    assert [t["scheme"] for t in top] == ["PMFME", "UDYOGINI"]  # highest subsidy first


def test_f2_missing_age_is_asked_not_guessed():
    p = {k: v for k, v in F1.items() if k != "age"}
    res = schemes.evaluate(p)
    assert by_id(res)["PMFME"]["missing"] == ["age"] and not by_id(res)["PMFME"]["eligible"]
    assert schemes.next_question(res) == "age"


def test_f3_small_loan_fails_stand_up_india():
    r = by_id(schemes.evaluate({**F1, "loan_need": 500_000, "new_unit": True}))
    assert r["STANDUP"]["failed_rules"] == ["STANDUP-4"]


def test_f4_turnover_three_lakh_gets_basic_registration(seeded):
    no_licence(seeded)
    with tx() as conn:
        a = fssai.set_turnover(conn, seeded, "3 lakh")
        assert a["reg_type"] == "basic" and a["turnover"] == 300_000 and a["status"] == "collecting"
        sheet = {r["field"]: r["value"] for r in fssai.form_a_sheet(conn, seeded)}
        assert "Form A" in sheet["Registration type"] and "Rs 100 per year" in sheet["Years and fee"]
        assert fssai.registration_type(1_500_000) == "state_licence"


def test_spoken_answers_are_parsed():
    assert schemes.parse("loan_need", "2 lakh") == 200_000
    assert schemes.parse("family_income", "1.5 lakh") == 150_000
    assert schemes.parse("shg_months", "2 saal") == 24
    assert schemes.parse("shg_months", "nahi") == 0
    assert schemes.parse("new_unit", "haan") is True
    assert schemes.parse("state", "karnataka mein") == "Karnataka"


def test_fssai_steps_in_order_and_number_checked(seeded):
    no_licence(seeded)
    with tx() as conn:
        fssai.set_turnover(conn, seeded, 300_000)
        try:
            fssai.advance(conn, seeded, "applied")
            raise AssertionError("applied without documents")
        except BusinessRuleError as e:
            assert "photo" in str(e)
        for d in fssai.DOCUMENTS:
            a = fssai.mark_document(conn, seeded, d)
        assert a["status"] == "documents_ready"
        a = fssai.advance(conn, seeded, "applied")
        assert a["status"] == "applied" and a["applied_on"]
        try:
            fssai.advance(conn, seeded, "registered", "1234")
            raise AssertionError("short number accepted")
        except BusinessRuleError as e:
            assert "14 digits" in str(e)
        a = fssai.advance(conn, seeded, "registered", "1 2 3 4 5 6 7 8 9 0 1 2 3 4")
        assert a["status"] == "registered" and a["number"] == "12345678901234"


def test_voice_tools_ask_then_explain(seeded):
    with TestClient(app) as c:
        r = c.post("/voice/schemes", json={"seller_id": seeded}, headers=H).json()
        assert r["ok"] and r["next_field"] == "age" and "How old" in r["say"]
        for field, value in [("age", "32"), ("state", "Karnataka"), ("shg_months", "2 years"), ("workers", "2"),
                             ("new_unit", "no"), ("loan_need", "2 lakh"), ("project_cost", "2 lakh"),
                             ("loan_default", "no"), ("family_income", "1.2 lakh")]:
            r = c.post("/voice/schemes", json={"seller_id": seeded, "field": field, "value": value}, headers=H).json()
        assert r["next_field"] is None and set(r["eligible"]) == {"PMFME", "MUDRA", "NRLM", "UDYOGINI"}
        assert "final decision" in r["say"]
        bad = c.post("/voice/schemes", json={"seller_id": seeded, "field": "age", "value": "abc"}, headers=H).json()
        assert bad["ok"] is False


def test_fssai_voice_tool_and_app_api(seeded):
    no_licence(seeded)
    with TestClient(app) as c:
        r = c.post("/voice/fssai", json={"seller_id": seeded, "action": "turnover", "value": "3 lakh"}, headers=H).json()
        assert r["ok"] and "basic registration" in r["say"]
        r = c.post("/voice/fssai", json={"seller_id": seeded, "action": "document", "value": "photo"}, headers=H).json()
        assert r["ok"] and "photo" not in r["say"].split("Still needed:")[1]
        st = c.get(f"/api/sellers/{seeded}/fssai").json()
        assert st["status"] == "collecting" and st["documents"]["photo"] is True and len(st["sheet"]) > 5
        assert c.post(f"/api/sellers/{seeded}/fssai", json={"action": "applied"}).status_code == 400
        sc = c.get(f"/api/sellers/{seeded}/schemes").json()
        assert sc["next_field"] == "age" and len(sc["results"]) == 7


def test_fssai_reminder_every_seven_days(seeded):
    no_licence(seeded)
    from datetime import timedelta
    from app import scheduler
    from app.db import today
    with tx() as conn:
        fssai.set_turnover(conn, seeded, 300_000)
        for d in fssai.DOCUMENTS:
            fssai.mark_document(conn, seeded, d)
        fssai.advance(conn, seeded, "applied")
        assert scheduler.fssai_reminders(conn) == 0                  # just applied
        conn.execute("UPDATE fssai_applications SET applied_on=? WHERE seller_id=?",
                     ((today() - timedelta(days=8)).isoformat(), seeded))
        assert scheduler.fssai_reminders(conn) == 1
        assert scheduler.fssai_reminders(conn) == 0                  # not again the same week
        call = conn.execute("SELECT kind FROM calls WHERE seller_id=? ORDER BY id DESC", (seeded,)).fetchone()
        assert call["kind"] == "fssai"

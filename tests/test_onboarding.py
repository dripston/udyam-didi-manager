"""Sign-up, the setup conversation, the short briefing, and the public-demo limits."""
from fastapi.testclient import TestClient

from app.main import app


def test_signup_makes_an_id_and_refuses_duplicates(seeded):
    with TestClient(app) as c:
        r = c.post("/api/sellers", json={"name": "Sita Devi", "phone": "98765 43210", "language": "Tamil", "village": "Melur"})
        assert r.status_code == 200, r.text
        sid = r.json()["seller"]["id"]
        assert sid.startswith("sita-devi-")
        dup = c.post("/api/sellers", json={"name": "Someone", "phone": "+919876543210"})
        assert dup.status_code == 400 and "already" in dup.json()["detail"]
        assert c.post("/api/sellers", json={"name": "X", "phone": "123"}).status_code == 400
        st = c.get(f"/api/sellers/{sid}/setup").json()
        assert st["ready"] is False and st["progress"] < 0.5
        assert c.get("/api/sellers/nobody/setup").status_code == 404


def test_setup_turn_saves_through_the_real_tools(seeded, monkeypatch):
    from app.services import llm

    def fake(msgs, tools, execute, after_tools=None):
        assert "Tamil" in msgs[0]["content"]             # she is spoken to in her language
        log = [{"tool": "add_product", "args": {}, "result": execute("add_product", {
                   "product": "Lime Pickle", "pack": "250g", "pack_qty": 0.25, "price": 90, "shelf_life_days": 120})},
               {"tool": "update_profile", "args": {}, "result": execute("update_profile", {"field": "upi_id", "value": "sita@upi"})},
               {"tool": "update_profile", "args": {}, "result": execute("update_profile", {"field": "call_time", "value": "6:30"})},
               {"tool": "update_profile", "args": {}, "result": execute("update_profile", {"field": "delivery_note", "value": "Pickup only"})},
               {"tool": "set_price", "args": {}, "result": execute("set_price", {"product": "Lime Pickle", "price": 1})}]
        return "Saved everything. Didi will call tomorrow morning. [DONE]", log
    monkeypatch.setattr(llm, "run_with_tools", fake)
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Sita", "phone": "9876500000", "language": "Tamil",
                                           "village": "Melur"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "I make lime pickle"}]}).json()
        assert r["done"] is True and "[DONE]" not in r["say"]
        assert [s["ok"] for s in r["saved"]] == [True, True, True, True, False]   # set_price is not a setup tool
        assert r["state"]["ready"] is True
        assert r["state"]["seller"]["call_time"] == "06:30"


def test_app_briefing_is_short(seeded):
    with TestClient(app) as c:
        b = c.get(f"/api/sellers/{seeded}/briefing").json()
        assert b["short"] and len(b["short"]) < len(b["say"])
        assert b["short"].count(".") <= 6


def test_costly_endpoints_are_rate_limited(seeded, monkeypatch):
    from app import limits
    monkeypatch.setattr(limits, "PER_MIN", 2)
    limits._hits.clear()
    with TestClient(app) as c:
        codes = [c.post("/api/translate", json={"text": "hi", "language": "en-IN"}).status_code for _ in range(3)]
        assert codes[:2] == [200, 200] and codes[2] == 429
        assert c.get(f"/api/sellers/{seeded}").status_code == 200       # normal pages are never limited
    limits._hits.clear()


def test_setup_turn_never_claims_saved_and_keeps_upi(seeded, monkeypatch):
    """If the model says nothing, Didi asks the next missing question instead of saying 'Saved',
    and a UPI id in her words is saved even when the model forgot to call the tool."""
    from app.services import llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: {"content": "\n"})
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811122233", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "hello"}]}).json()
        assert not r["say"].startswith("Saved") and "make" in r["say"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "my upi is gita.p@okaxis"}]}).json()
        assert r["state"]["seller"]["upi_id"] == "gita.p@okaxis" and r["say"].startswith("Saved")


def test_saved_turn_needs_only_one_model_call(seeded, monkeypatch):
    """After a successful save, Didi's next line is written in code: the model is called once, not twice."""
    from app.services import llm
    calls = []

    def chat(msgs, tools=None, **k):
        calls.append(1)
        return {"content": "", "tool_calls": [{"id": "t1", "function": {"name": "update_profile",
                "arguments": '{"field": "upi_id", "value": "gita@okaxis"}'}}]}
    monkeypatch.setattr(llm, "chat", chat)
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811100001", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "gita@okaxis"}]}).json()
        assert len(calls) == 1
        assert r["say"].startswith("Saved the UPI id: gita@okaxis.") and "make" in r["say"]   # next missing step: products


def test_voice_turn_in_one_request(seeded, monkeypatch):
    """/setup/talk: her recording in -> what Didi heard, her reply and her voice out, in one response."""
    from app.services import assistant, llm, speech
    monkeypatch.setattr(assistant, "transcribe", lambda data, name: {"text": "my upi is gita@okaxis", "language": "en-IN"})
    monkeypatch.setattr(llm, "chat", lambda *a, **k: {"content": "", "tool_calls": [{"id": "t1", "function": {
        "name": "update_profile", "arguments": '{"field": "upi_id", "value": "gita@okaxis"}'}}]})
    monkeypatch.setattr(speech, "tts", lambda text, lang: b"ID3fake")
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811100002", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/talk", files={"audio": ("a.wav", b"RIFF0000", "audio/wav")},
                   data={"history": '[{"role": "didi", "text": "What is your UPI id?"}]'}).json()
        assert r["heard"] == "my upi is gita@okaxis"
        assert r["state"]["seller"]["upi_id"] == "gita@okaxis"
        assert r["audio"]                                  # base64 of Didi's voice

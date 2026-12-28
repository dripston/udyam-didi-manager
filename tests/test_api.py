from fastapi.testclient import TestClient

from app.main import app

H = {"X-Didi-Key": "test-key"}


def client():
    return TestClient(app)


def test_voice_tools_need_key(seeded):
    with client() as c:
        assert c.post("/voice/briefing", json={"seller_id": seeded}).status_code == 401


def test_voice_briefing(seeded):
    with client() as c:
        r = c.post("/voice/briefing", json={"seller_id": seeded}, headers=H).json()
        assert r["ok"] and "to pack" in r["say"]


def test_voice_record_batch_with_spoken_number(seeded):
    with client() as c:
        r = c.post("/voice/record-batch", json={"seller_id": seeded, "product": "aam ka achar",
                                                "quantity": "5 kg"}, headers=H).json()
        assert r["ok"] and "Recorded batch" in r["say"]


def test_voice_limit_comes_back_as_speech_not_error(seeded):
    with client() as c:
        r = c.post("/voice/record-batch", json={"seller_id": seeded, "product": "chocolate",
                                                "quantity": 2}, headers=H).json()
        assert r["ok"] is False and "No product" in r["say"]


def test_voice_delay_order_tells_customer(seeded):
    with client() as c:
        r = c.post("/voice/update-order", json={"seller_id": seeded, "customer_name": "Meena",
                                                "action": "delay", "days": 1}, headers=H).json()
        assert r["ok"] and "Meena has been told" in r["say"]
        msgs = c.get(f"/api/sellers/{seeded}/messages").json()
        assert any("instead" in m["text"] for m in msgs if m["direction"] == "out")


def test_voice_decide_complaint(seeded):
    with client() as c:
        issues = c.get(f"/api/sellers/{seeded}/issues", params={"status": "open"}).json()
        iid = next(i["id"] for i in issues if i["type"] == "complaint")
        r = c.post("/voice/decide-issue", json={"seller_id": seeded, "issue_id": iid,
                                                "decision": "resend"}, headers=H).json()
        assert r["ok"] and "Replacement" in r["say"]


def test_voice_pause_and_ask(seeded):
    with client() as c:
        assert c.post("/voice/availability", json={"seller_id": seeded, "action": "pause", "days": 2},
                      headers=H).json()["ok"]
        r = c.post("/voice/ask", json={"seller_id": seeded, "topic": "pending_payments"}, headers=H).json()
        assert "pending" in r["say"]


def test_backoffice_overview(seeded):
    with client() as c:
        o = c.get(f"/api/sellers/{seeded}/overview").json()
        assert len(o["daily"]) == 14 and o["stock"]


def test_sarvam_webhook_inbound(seeded):
    with client() as c:
        r = c.post("/webhooks/sarvam", json={
            "app_id": "a", "app_version": 1, "deployment_id": "d", "interaction_id": "i1",
            "user_phone_number": "+919111111111", "agent_phone_number": "+918000000000", "duration": 42,
            "output_agent_variables": {"call_summary": "Recorded a new batch."},
            "interaction_transcript": [{"role": "agent", "en_text": "Namaste"}]})
        assert r.json()["ok"]
        calls = c.get(f"/api/sellers/{seeded}/calls").json()
        assert calls[0]["summary"] == "Recorded a new batch."


def test_whatsapp_verify():
    with client() as c:
        r = c.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "didi-verify",
                                                "hub.challenge": "123"})
        assert r.text == "123"


def test_health_endpoint(seeded):
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    b = r.json()
    assert b["ok"] is True and b["checks"]["database"] == "ok"
    assert b["checks"]["scheduler"] == "disabled"       # tests run without the scheduler

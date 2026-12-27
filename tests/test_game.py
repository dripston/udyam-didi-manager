"""The game layer must follow real data and never reward the wrong things."""
from fastapi.testclient import TestClient

from app.main import app
from app.services import game


def get(sid):
    with TestClient(app) as c:
        r = c.get(f"/api/sellers/{sid}/game")
        assert r.status_code == 200
        return r.json()


def act(sid, oid, action):
    with TestClient(app) as c:
        return c.post(f"/api/sellers/{sid}/orders/{oid}/action", json={"action": action})


def test_game_shape(seeded):
    g = get(seeded)
    for k in ("xp", "level", "name", "stage", "next", "progress", "streak", "badges", "quests"):
        assert k in g
    assert len(g["streak"]) == 7
    assert 1 <= g["level"] <= 5 and g["stage"] in (1, 2, 3)


def test_packing_gives_xp_and_ticks_the_quest(seeded):
    g = get(seeded)
    pack = [q for q in g["quests"] if q["kind"] == "pack" and not q["done"]]
    assert pack, "seed should have an order to pack"
    oid = pack[0]["id"]
    assert act(seeded, oid, "packed").status_code == 200
    g2 = get(seeded)
    assert g2["xp"] == g["xp"] + game.XP["packed"]
    assert any(q["kind"] == "pack" and q["id"] == oid and q["done"] for q in g2["quests"])


def test_health_issue_is_not_a_quest_and_any_decision_gives_same_xp(seeded):
    with TestClient(app) as c:
        issues = c.get(f"/api/sellers/{seeded}/issues?status=open").json()
    health = [i for i in issues if i["type"] == "health"]
    g = get(seeded)
    assert not any(q["kind"] == "issue" and q["id"] in [h["id"] for h in health] for q in g["quests"])
    assert game.XP["decided"] == 20


def test_levels_need_real_numbers():
    lv = game.level_of({"delivered": 30, "repeat": 4, "earned": 0, "fssai": 0})
    assert lv["level"] == 2                       # 25 delivered but only 4 repeat customers -> not LV 3
    assert lv["next"]["level"] == 3
    lv = game.level_of({"delivered": 200, "repeat": 50, "earned": 50000, "fssai": 0})
    assert lv["level"] == 4                       # LV 5 needs the FSSAI number
    assert any(n["key"] == "fssai" and n["have"] == 0 for n in lv["next"]["needs"])


def test_manual_order_endpoint(seeded):
    with TestClient(app) as c:
        r = c.post(f"/api/sellers/{seeded}/orders",
                   json={"customer_name": "Walk-in Sita", "product": "aam ka achar", "pack": "500g", "packs": 1})
        assert r.status_code == 200 and "recorded" in r.json()["say"]
        bad = c.post(f"/api/sellers/{seeded}/orders", json={"customer_name": "X", "product": "chocolate", "packs": 1})
        assert bad.status_code == 400


def test_customer_told_the_truth_when_llm_fails_after_order(seeded, monkeypatch):
    """The model placed the order, then timed out: the customer must hear the order number, not 'try again'."""
    from app.services import customer_agent, llm

    def fake(msgs, tools, execute, **k):
        e = llm.LLMError("timed out")
        e.tool_log = [{"tool": "confirm_order", "args": {}, "result": {
            "order_id": 99, "summary": "2 x Mango Pickle 500g", "total": 340.0, "due_date": "2026-12-28", "upi_link": None}}]
        raise e
    monkeypatch.setattr(llm, "run_with_tools", fake)
    reply = customer_agent.handle_message(seeded, "+919800000999", "yes", "Test")
    assert "Order 99" in reply and "busy" not in reply


def test_translation_cache_survives_a_damaged_file(tmp_path, monkeypatch):
    from app.services import speech
    monkeypatch.setattr(speech, "CACHE", tmp_path)
    monkeypatch.setattr(speech, "_mem", None)
    (tmp_path / "translations.json").write_bytes(b"\xbe\xff not json")
    monkeypatch.setattr("app.services.messaging.translate", lambda text, lang: "anuvaad")
    assert speech.translate("hello", "hi-IN") == "anuvaad"
    assert speech.translate("hello", "hi-IN") == "anuvaad"


def test_settings_use_the_same_rules_as_voice(seeded):
    with TestClient(app) as c:
        assert c.post(f"/api/sellers/{seeded}/profile", json={"field": "call_time", "value": "7:30"}).status_code == 200
        assert c.get(f"/api/sellers/{seeded}").json()["call_time"] == "07:30"
        bad = c.post(f"/api/sellers/{seeded}/profile", json={"field": "call_time", "value": "23"})
        assert bad.status_code == 400 and "morning" in bad.json()["detail"]
        assert c.post(f"/api/sellers/{seeded}/profile", json={"field": "phone", "value": "x"}).status_code == 400
        assert c.post(f"/api/sellers/{seeded}/availability", json={"action": "pause", "days": 2}).status_code == 200
        assert c.get(f"/api/sellers/{seeded}").json()["paused_until"]
        assert c.post(f"/api/sellers/{seeded}/availability", json={"action": "resume"}).status_code == 200
        r = c.post(f"/api/sellers/{seeded}/price", json={"product": "Mango Pickle", "pack": "500g", "price": 150, "min_price": 200})
        assert r.status_code == 400            # lowest price above the price
        r = c.post(f"/api/sellers/{seeded}/products", json={"product": "Fresh Curry", "pack": "500g", "pack_qty": 0.5,
                                                             "price": 100, "shelf_life_days": 2})
        assert r.status_code == 400            # perishable: not supported yet


def test_customer_face_pick(seeded):
    with TestClient(app) as c:
        cid = c.get(f"/api/sellers/{seeded}/customers").json()[0]["id"]
        assert c.post(f"/api/sellers/{seeded}/customers/{cid}/face", json={"face": "kamla"}).status_code == 200
        assert next(x for x in c.get(f"/api/sellers/{seeded}/customers").json() if x["id"] == cid)["face"] == "kamla"
        assert c.post(f"/api/sellers/{seeded}/customers/{cid}/face", json={"face": "batman"}).status_code == 400


def test_demo_reset_restores_seed(seeded):
    with TestClient(app) as c:
        oid = c.get(f"/api/sellers/{seeded}/orders?status=confirmed").json()[0]["id"]
        c.post(f"/api/sellers/{seeded}/orders/{oid}/action", json={"action": "cancel"})
        before = len(c.get(f"/api/sellers/{seeded}/orders?status=confirmed").json())
        assert c.post("/api/demo/reset").status_code == 200
        assert len(c.get(f"/api/sellers/{seeded}/orders?status=confirmed").json()) == before + 1


def test_typed_command_runs_a_real_tool(seeded, monkeypatch):
    """The mic assistant must act through the voice tools (same rules), not make things up."""
    from app.services import llm

    def fake(msgs, tools, execute, **k):
        r = execute("update_order", {"action": "packed", "customer_name": "Meena"})
        return r["say"], [{"tool": "update_order", "args": {}, "result": r}]
    monkeypatch.setattr(llm, "run_with_tools", fake)
    with TestClient(app) as c:
        r = c.post(f"/api/sellers/{seeded}/command", json={"text": "Meena ka order pack ho gaya"}).json()
        assert r["actions"] == ["update_order"] and "packed" in r["say"]
        assert any(o["customer"] == "Meena" and o["status"] == "packed" for o in c.get(f"/api/sellers/{seeded}/orders").json())

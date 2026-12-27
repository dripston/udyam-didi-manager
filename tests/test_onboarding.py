"""Sign-up, the setup conversation, the short briefing, and the public-demo limits."""
from fastapi.testclient import TestClient

from app.main import app


def test_signup_makes_an_id_and_checks_the_number(seeded):
    with TestClient(app) as c:
        r = c.post("/api/sellers", json={"name": "Sita Devi", "phone": "98765 43210", "language": "Tamil", "village": "Melur"})
        assert r.status_code == 200, r.text
        sid = r.json()["seller"]["id"]
        assert sid.startswith("sita-devi-")
        assert c.post("/api/sellers", json={"name": "X", "phone": "123"}).status_code == 400
        st = c.get(f"/api/sellers/{sid}/setup").json()
        assert st["ready"] is False and st["progress"] < 0.5
        assert c.get("/api/sellers/nobody/setup").status_code == 404


def _fake_extract(answers):
    """Stands in for the fast model: returns the next canned extraction, and records the step it was asked."""
    asked = []

    def chat(msgs, tools=None, tool_choice=None, **k):
        step = tool_choice["function"]["name"]
        asked.append(step)
        args = answers.pop(0) if answers else {}
        import json
        return {"content": "", "tool_calls": [{"id": "t", "function": {"name": step, "arguments": json.dumps(args)}}]}
    return chat, asked


def test_setup_walks_every_step_through_the_real_tools(seeded, monkeypatch):
    """The code asks each question in turn; the model only reads her answer. One model call per turn."""
    from app.services import llm, speech
    monkeypatch.setattr(speech, "translate", lambda text, lang: text)
    chat, asked = _fake_extract([
        {"items": [{"product": "Lime Pickle", "pack": "250g", "pack_qty": 0.25, "price": 90, "shelf_life_days": 120}]},
        {"items": [], "no_more": True},
        {"delivery_note": "Pickup only", "answers_question": True},
        {"call_time": "6:30", "answers_question": True},
        {"no_fssai": True, "answers_question": True},
    ])
    monkeypatch.setattr(llm, "chat", chat)
    said = ["lime pickle 250g 90 rupees, 4 months", "no", "sita at upi", "pickup only", "6:30", "no fssai"]
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Sita", "phone": "9876500000", "language": "Tamil",
                                           "village": "Melur"}).json()["seller"]["id"]
        h = []
        for text in said:
            h.append({"role": "seller", "text": text})
            r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": h}).json()
            h.append({"role": "didi", "text": r["say"]})
        assert len(asked) == 5                     # one call per turn; "sita at upi" is read in code, no call
        assert r["done"] is True and r["state"]["ready"] is True
        assert r["state"]["seller"]["call_time"] == "06:30" and r["state"]["seller"]["upi_id"] == "sita@upi"


def test_setup_never_saves_a_price_she_did_not_say(seeded, monkeypatch):
    """If the model invents a pack or a price, nothing is saved and Didi asks for it."""
    from app.services import llm
    chat, _ = _fake_extract([{"items": [{"product": "Papad", "pack": "250g", "pack_qty": 0.25, "price": 30, "shelf_life_days": 60}]}])
    monkeypatch.setattr(llm, "chat", chat)
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811122233", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "I make papad"}]}).json()
        assert r["state"]["steps"][2]["done"] is False
        assert "pack size and its price" in r["say"] and "noted" not in r["say"]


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


def test_upi_id_said_early_is_kept_and_model_failure_is_honest(seeded, monkeypatch):
    """A UPI id in her words is saved even before Didi asks for it; if the model fails, Didi says she
    did not catch it and asks again, never 'noted'."""
    from app.services import llm
    def broken(*a, **k):
        raise llm.LLMError("down")
    monkeypatch.setattr(llm, "chat", broken)
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811100001", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "hello"}]}).json()
        assert r["say"].startswith("Sorry, I did not catch that.") and "make" in r["say"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": "my upi is gita.p@okaxis"}]}).json()
        assert r["state"]["seller"]["upi_id"] == "gita.p@okaxis" and "noted your UPI id" in r["say"]


def test_voice_turn_in_one_request(seeded, monkeypatch):
    """/setup/talk: her recording in -> what Didi heard, her reply and her voice out, in one response."""
    from app.services import assistant, llm, speech
    monkeypatch.setattr(assistant, "transcribe", lambda data, name: {"text": "my upi is gita@okaxis", "language": "en-IN"})
    monkeypatch.setattr(llm, "chat", lambda *a, **k: {"content": "", "tool_calls": [{"id": "t1", "function": {
        "name": "products", "arguments": '{"items": []}'}}]})
    monkeypatch.setattr(speech, "tts", lambda text, lang: b"ID3fake")
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Gita", "phone": "9811100002", "village": "Pali", "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/talk", files={"audio": ("a.wav", b"RIFF0000", "audio/wav")},
                   data={"history": '[{"role": "didi", "text": "What is your UPI id?"}]'}).json()
        assert r["heard"] == "my upi is gita@okaxis"
        assert r["state"]["seller"]["upi_id"] == "gita@okaxis"
        assert r["audio"]                                  # base64 of Didi's voice


def test_spoken_upi_ids_are_read_in_code():
    from app.services.onboarding import spoken_upi as u
    assert u("R E H double A N at the rate Canara") == "rehaan@canara"
    assert u("Hey, I said for UPI payments it's R E H double A N at the rate Canara, not pickup", True) == "rehaan@canara"
    assert u("sita dot p at the rate ok axis") == "sita.p@okaxis"
    assert u("ram 123 at ybl", True) == "ram123@ybl"
    assert u("my number is 9876543210 at ybl", True) == "9876543210@ybl"
    assert u("I deliver at home") is None and u("pickup at home", False) is None


def test_everything_in_one_message_fills_the_whole_shop(seeded, monkeypatch):
    from app.services import llm
    chat, asked = _fake_extract([{"items": [{"product": "Papad", "pack": "250 grams", "pack_qty": 0.25, "price": 30,
                                             "shelf_life_days": 30}], "delivery_note": "Pickup at home in Dasarahalli",
                                  "call_time": "05:00", "no_fssai": True, "answers_question": True}])
    monkeypatch.setattr(llm, "chat", chat)
    said = ("I sell papad, 250 grams, my price is 30 rupees and it's good for 30 days. My UPI is R E H double A N "
            "at the rate Canara and pickup is at home in Dasarahalli Bengaluru and morning call time is 5:00 AM. "
            "I do not have the Fasai number.")
    with TestClient(app) as c:
        sid = c.post("/api/sellers", json={"name": "Rehaan", "phone": "9811100003", "village": "Bengaluru",
                                           "language": "English"}).json()["seller"]["id"]
        r = c.post(f"/api/sellers/{sid}/setup/turn", json={"history": [{"role": "seller", "text": said}]}).json()
        se = r["state"]["seller"]
        assert r["done"] is True and len(asked) == 1
        assert se["upi_id"] == "rehaan@canara" and se["call_time"] == "05:00" and "Dasarahalli" in se["delivery_note"]


def test_partial_upi_corrections_in_code():
    from app.services.onboarding import partial_upi_fix as f
    assert f("rehan@canara", "It's double A N") == "rehaan@canara"
    assert f("rehan@canara", "no it's rehaan") == "rehaan@canara"
    assert f("rehaan@canara", "It's double A N") is None
    assert f("rehan@canara", "pickup only") is None


def test_whatsapp_webhook_checks_meta_signature(seeded, monkeypatch):
    import hashlib, hmac, json
    from app import config
    from app.services import customer_agent
    got = []
    monkeypatch.setattr(config, "WHATSAPP_APP_SECRET", "s3cret")
    monkeypatch.setattr(customer_agent, "handle_message", lambda *a: got.append(a))
    body = json.dumps({"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": "1"},
            "contacts": [{"wa_id": "919000000001", "profile": {"name": "Asha"}}],
            "messages": [{"from": "919000000001", "type": "text", "text": {"body": "hi"}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    with TestClient(app) as c:
        assert c.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 403
        assert c.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert got and got[0][1] == "+919000000001" and got[0][2] == "hi"


def test_telegram_shop_orders_with_buttons_and_no_model(seeded, monkeypatch):
    from app import config
    from app.services import customer_agent, inventory, messaging, telegram_shop
    from app.db import tx, row
    calls, asked = [], []
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(messaging, "telegram", lambda method, **p: calls.append((method, p)) or {"ok": True})
    monkeypatch.setattr(customer_agent, "handle_message", lambda *a: asked.append(a))
    H = {"X-Telegram-Bot-Api-Secret-Token": messaging.telegram_secret()}
    def tap(data):
        return {"callback_query": {"id": "1", "data": data, "from": {"first_name": "Asha"},
                                   "message": {"message_id": 5, "chat": {"id": 777, "type": "private"}}}}
    def buttons():
        return [b["callback_data"] for r in calls[-1][1]["reply_markup"]["inline_keyboard"] for b in r]
    with TestClient(app) as c:
        assert c.post("/webhooks/telegram", json={"message": {"chat": {"id": 777, "type": "private"}, "text": "/start"}}).status_code == 403
        c.post("/webhooks/telegram", headers=H, json={"message": {"chat": {"id": 777, "type": "private"},
                                                                  "from": {"first_name": "Asha"}, "text": "/start"}})
        assert calls[-1][0] == "sendMessage" and "Tap what you" in calls[-1][1]["text"]
        product = next(b for b in buttons() if b.startswith("p:"))
        c.post("/webhooks/telegram", headers=H, json=tap(product))
        assert calls[-1][0] == "editMessageText" and "How many" in calls[-1][1]["text"]
        c.post("/webhooks/telegram", headers=H, json=tap(f"q:{product[2:]}:2"))
        assert any(b.startswith("c:") for b in buttons())
        c.post("/webhooks/telegram", headers=H, json=tap(f"c:{product[2:]}:2"))
        assert "placed" in calls[-1][1]["text"]
        paid = next(b for b in buttons() if b.startswith("paid:"))
        c.post("/webhooks/telegram", headers=H, json=tap(f"c:{product[2:]}:2"))      # double tap: not placed twice
        assert "already placed" in calls[-1][1]["text"]
        c.post("/webhooks/telegram", headers=H, json=tap(paid))
        assert "will check" in calls[-1][1]["text"]
        c.post("/webhooks/telegram", headers=H, json={"message": {"chat": {"id": 777, "type": "private"},
                                                                  "text": "does the mango pickle have garlic?"}})
    with tx() as conn:
        o = row(conn.execute("SELECT o.* FROM orders o JOIN customers c ON c.id=o.customer_id WHERE c.phone='tg:777'"))
        assert o["channel"] == "telegram" and o["payment_status"] == "claimed"
    assert asked and asked[0][1:3] == ("tg:777", "does the mango pickle have garlic?")   # only typed questions use Didi


def test_telegram_replies_keep_the_chat_id(seeded, monkeypatch):
    from app import config
    from app.services import messaging
    from app.db import tx
    sent = []
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(messaging, "telegram", lambda method, **p: sent.append((method, p)) or {"ok": True})
    with tx() as conn:
        from app.services import orders
        cust = orders.get_or_create_customer(conn, config.TELEGRAM_SELLER_ID, "tg:9876543210", "Asha")
        assert cust["phone"] == "tg:9876543210"
        assert messaging.send(conn, config.TELEGRAM_SELLER_ID, cust["id"], "Namaste") == "sent"
    assert sent[-1][1]["chat_id"] == "9876543210" and sent[-1][1]["text"] == "Namaste"


def test_telegram_home_delivery_asks_address_once(seeded, monkeypatch):
    from app import config
    from app.services import messaging
    from app.db import tx, row
    calls = []
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(messaging, "telegram", lambda method, **p: calls.append((method, p)) or {"ok": True})
    with tx() as conn:
        conn.execute("UPDATE sellers SET delivery_fee=20 WHERE id=?", (config.TELEGRAM_SELLER_ID,))
    H = {"X-Telegram-Bot-Api-Secret-Token": messaging.telegram_secret()}
    tap = lambda d: {"callback_query": {"id": "1", "data": d, "message": {"message_id": 5, "chat": {"id": 888, "type": "private"}}}}
    say = lambda t: {"message": {"chat": {"id": 888, "type": "private"}, "text": t}}
    buttons = lambda: [b["callback_data"] for r in calls[-1][1]["reply_markup"]["inline_keyboard"] for b in r]
    with TestClient(app) as c:
        c.post("/webhooks/telegram", headers=H, json=say("/start"))
        sku = next(b for b in buttons() if b.startswith("p:"))[2:]
        c.post("/webhooks/telegram", headers=H, json=tap(f"q:{sku}:1"))
        assert f"d:{sku}:1" in buttons() and "+₹20" in str(calls[-1][1]["reply_markup"])
        c.post("/webhooks/telegram", headers=H, json=tap(f"d:{sku}:1"))
        assert "address" in calls[-1][1]["text"]
        c.post("/webhooks/telegram", headers=H, json=say("House 12, Temple Street, Rampur"))
        assert "Temple Street" in calls[-1][1]["text"] and f"cd:{sku}:1" in buttons()
        c.post("/webhooks/telegram", headers=H, json=tap(f"cd:{sku}:1"))
        assert "placed" in calls[-1][1]["text"] and "Delivery to" in calls[-1][1]["text"]
    with tx() as conn:
        o = row(conn.execute("SELECT o.* FROM orders o JOIN customers c ON c.id=o.customer_id WHERE c.phone='tg:888'"))
        assert o["delivery_mode"] == "delivery" and o["notes"] == "House 12, Temple Street, Rampur"


def test_each_shop_has_its_own_telegram_link(seeded, monkeypatch):
    from app import config
    from app.services import messaging, telegram_shop
    from app.db import tx, row, now_iso
    calls = []
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(telegram_shop, "_bot_name", "Udyam_didi_bot")
    monkeypatch.setattr(messaging, "telegram", lambda method, **p: calls.append((method, p)) or {"ok": True})
    with tx() as conn:
        conn.execute("INSERT INTO sellers (id, name, phone, language, created_at) VALUES ('meena-x', 'Meena', '+919000000077', 'Hindi', ?)", (now_iso(),))
    H = {"X-Telegram-Bot-Api-Secret-Token": messaging.telegram_secret()}
    say = lambda t: {"message": {"chat": {"id": 999, "type": "private"}, "text": t}}
    with TestClient(app) as c:
        assert c.get("/api/sellers/meena-x/shop-links").json()["telegram"] == "https://t.me/Udyam_didi_bot?start=meena-x"
        c.post("/webhooks/telegram", headers=H, json=say("/start meena-x"))
        assert "Meena" in calls[-1][1]["text"]
        c.post("/webhooks/telegram", headers=H, json=say("hi"))           # remembered: still Meena's shop
        assert "Meena" in calls[-1][1]["text"]
        new_chat = lambda t: {"message": {"chat": {"id": 555, "type": "private"}, "text": t}}
        c.post("/webhooks/telegram", headers=H, json=new_chat("hi"))       # no link: pick a shop, no silent Lakshmi
        kb = calls[-1][1]["reply_markup"]["inline_keyboard"]
        assert "Which shop" in calls[-1][1]["text"] and ["s:meena-x"] in [[b["callback_data"] for b in r] for r in kb]
        c.post("/webhooks/telegram", headers=H, json={"callback_query": {"id": "1", "data": "s:meena-x",
               "message": {"chat": {"id": 555}, "message_id": 7}, "from": {"first_name": "Ravi"}}})
        assert "Meena" in [p for m, p in calls if m == "sendMessage"][-1]["text"]
        c.post("/webhooks/telegram", headers=H, json=new_chat("hi"))       # picked once, remembered
        assert "Meena" in calls[-1][1]["text"]
    with tx() as conn:
        assert row(conn.execute("SELECT seller_id FROM customers WHERE phone='tg:999'"))["seller_id"] == "meena-x"


def test_demo_numbers_are_never_dialled(seeded, monkeypatch):
    from app.services import sarvam_calls
    from app.db import tx
    monkeypatch.setattr(sarvam_calls, "platform_enabled", lambda: True)
    monkeypatch.setattr(sarvam_calls.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("dialled")))
    with tx() as conn:
        r = sarvam_calls.place_call(conn, {"id": "lakshmi", "phone": "+919000000000", "name": "L", "language": "Hindi"}, "briefing")
    assert r["status"] == "skipped"


def test_call_saves_a_spoken_upi_id(seeded, monkeypatch):
    from app import config
    with TestClient(app) as c:
        r = c.post("/voice/update-profile", headers={"X-Didi-Key": config.DIDI_TOOL_KEY},
                   json={"seller_id": "lakshmi", "field": "upi_id", "value": "rehaan at the rate ok axis"})
        assert r.status_code == 200, r.text
        assert c.get("/api/sellers/lakshmi/setup").json()["seller"]["upi_id"] == "rehaan@okaxis"
        for heard in ("rehaan.canara", "rehaan canara"):      # what the speech engine really sent on a call
            c.post("/voice/update-profile", headers={"X-Didi-Key": config.DIDI_TOOL_KEY},
                   json={"seller_id": "lakshmi", "field": "upi_id", "value": heard})
            assert c.get("/api/sellers/lakshmi/setup").json()["seller"]["upi_id"] == "rehaan@canara"


def test_same_number_can_start_a_fresh_shop(seeded):
    with TestClient(app) as c:
        a = c.post("/api/sellers", json={"name": "Reena", "phone": "9000000123", "village": "Hosur"}).json()["seller"]
        b = c.post("/api/sellers", json={"name": "Reena", "phone": "9000000123", "village": "Hosur"})
        assert b.status_code == 200, b.text
        b = b.json()["seller"]
        assert b["id"] != a["id"]
        assert c.get("/api/sellers/find", params={"phone": "9000000123"}).json()["id"] == b["id"]
        assert a["id"] not in [s["id"] for s in c.get("/api/sellers").json()]     # old one archived, hidden

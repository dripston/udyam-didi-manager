# Udyam Didi: AI business manager for home food makers

A woman makes pickles, papad and masalas at home. Didi runs the business side:

- **Customers (WhatsApp, any Indian language):** browse the catalogue, get prices, place orders in two steps (draft, then confirm), get a UPI link, report problems.
- **Seller (phone calls, 11 languages):** a morning voice briefing, then her spoken answers update everything: batches, order changes, refunds, prices, pause/resume.
- **Rules the AI cannot break** (they live in code, not in the prompt): lowest price, bulk-discount rules, stock limits, FIFO by batch, no sale within 3 days of best-before, big orders need her approval, a customer's "I paid" is never treated as paid, health complaints hold the batch at once.

```
 Customer ──WhatsApp──► /webhooks/whatsapp ─► customer_agent (Sarvam LLM + tools) ─┐
                                                                                    ▼
 Seller ◄──phone call── Sarvam Voice Agent ──HTTP tools──► /voice/* ──► services ─► SQLite
                              ▲                                              │
                              └── scheduler: morning call / urgent call ◄────┘
 Seller app (frontend/, at /app) ─────────────► /api/*  (back office)
```

## Live

- App: https://udyam-didi-manager.vercel.app (landing page → start a shop, or watch the demo)
- Android app: https://udyam-didi-manager.vercel.app/app/udyam-didi.apk (a Trusted Web Activity built with PWABuilder; opens the site full screen)
- Backend: https://udyam-didi-api.onrender.com (Render free plan)

### How it is deployed

- **Frontend on Vercel**, project root `frontend/`. `npm run build:vercel` builds into `vercel-out/app` and copies `vercel-root/` (robots.txt, `.well-known/assetlinks.json` for the Android app). `vercel.json` sends `/` to `/app/` and forwards `/api/*` and `/sim/*` to Render, so the browser only ever talks to one origin (no CORS, mic works over https).
- **Backend on Render free** (`render.yaml`). The free disk is wiped on every restart or deploy and the service sleeps after 15 minutes idle (first request then takes ~1 minute). `DIDI_SEED_DEMO=1` re-creates the demo shop on boot; **real sign-ups do not survive a restart**. Scheduled morning calls do not run while it sleeps. For real use: a paid instance with a disk, or Postgres.
- Secrets (`SARVAM_API_KEY`, `DIDI_TOOL_KEY`) are set in Render, never in git.
- **Android signing key**: kept outside git in `signing/` (keystore + passwords). The same key is needed for every future update and for the Play Store; `assetlinks.json` holds its fingerprint.

### Onboarding

`#/start`: name, mobile, village and language → shop created → a ~5 minute talk with Didi (in the browser, by voice or typing; or "Didi, call me" once `SARVAM_WORKSPACE_API_KEY` is set) → each answer is saved through the same tools the phone agent uses, and the checklist beside the talk fills in live → her app opens. There is no login yet: anyone with the link can open any shop.

## Run

```powershell
uv sync
uv run python -m scripts.seed_demo --reset --phone +91XXXXXXXXXX   # demo seller "lakshmi"
powershell -ExecutionPolicy Bypass -File start.ps1                  # backend + Cloudflare tunnel
uv run pytest -q                                                    # 26 tests
```

API docs: http://localhost:8000/docs. Status (what is live and what is simulated): http://localhost:8000/

**The quick-tunnel URL changes every time cloudflared restarts.** The Sarvam agent's 10 tools point at the URL, so update them after a restart, or set up a named Cloudflare tunnel so the URL stays fixed.

## The Sarvam voice agent

- Agent: **Udyam Didi - Business Manager** (`Udyam-Didi--fd395844-5b58`). Version 1 is committed; version 2 is the editable draft.
- Variables per call: `seller_id`, `seller_name`, `call_reason` (`briefing` | `urgent` | `inbound`).
- After the call it fills in: `call_summary`, `call_outcome`. The call counts as a success when `call_outcome` is `business_updated` or `informed_only`.
- Every tool sends header `X-Didi-Key` (= `DIDI_TOOL_KEY` in `.env`), plus `seller_id`. Every response is `{"ok": bool, "say": "..."}`, and the agent speaks `say`. When a business rule refuses something, the response is still HTTP 200, with `ok:false` and the reason in `say`.

| Agent tool | Endpoint | What it does |
|---|---|---|
| get_briefing | POST /voice/briefing | urgent issues, orders to pack, stock plan and shopping list, money, open issues, promises |
| ask_business | POST /voice/ask | earnings, dues, stock, today's orders, top products, issues |
| record_batch | POST /voice/record-batch | new batch, which gets a code and best-before date |
| correct_stock | POST /voice/stock-count | physical count (stock can only be reduced) |
| update_order | POST /voice/update-order | delay / cancel / packed / delivered / payment_received; the customer is messaged |
| record_manual_order | POST /voice/manual-order | an order she took herself |
| decide_issue | POST /voice/decide-issue | refund / resend / reject / approve / release_batch / discard_batch / done |
| set_availability | POST /voice/availability | pause or resume new orders |
| save_product | POST /voice/add-product | new product or pack, with price and lowest price |
| update_profile | POST /voice/update-profile | UPI id, FSSAI number, call time, village, delivery note, language |

(`POST /voice/set-price` also exists; the agent changes prices through `save_product`.)

**Tested end to end through the tunnel (text chat on the agent).** It fetched the briefing and led with the health complaint. On her instruction it withdrew the batch and refunded the customer, which resolved the issue. It also recorded a 10 kg batch, delayed Meena's order (Meena was messaged), answered earnings and dues, and marked a payment as received.

## `.env`: what is filled and what you must add

| Key | Status |
|---|---|
| SARVAM_API_KEY | set (LLM, translate) |
| DIDI_TOOL_KEY, PUBLIC_BASE_URL | set (start.ps1 updates the URL) |
| SARVAM_ORG_ID, SARVAM_WORKSPACE_ID, SARVAM_AGENT_ID, SARVAM_AGENT_VERSION, SARVAM_CONNECTION_ID, SARVAM_AGENT_PHONE | set |
| **SARVAM_WORKSPACE_API_KEY** | **you add it.** Create it in the Sarvam Agents portal (workspace settings, API keys). The normal `api.sarvam.ai` key is rejected by the calling API ("Invalid API key format"). Until it is set, morning and urgent calls are logged as `pending` and not dialled. |
| SARVAM_DEPLOYMENT_ID | optional: an inbound deployment so she can call Didi. Both numbers on the connection are currently used by the Jodi agent. |
| WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID | optional: Meta WhatsApp Cloud API. Without them, messages are stored as `simulated`; use `POST /sim/customer-message` to chat as a customer. |

## Back-office API for the frontend (`/api`)

| Method | Path | Use |
|---|---|---|
| GET/POST | /api/sellers | list sellers / register a seller |
| GET | /api/sellers/{sid} | profile |
| GET | /api/sellers/{sid}/overview | dashboard: 14-day earnings and orders, stock plans, issues, dues |
| GET | /api/sellers/{sid}/briefing | preview today's briefing text (does not mark promises read) |
| POST | /api/sellers/{sid}/call-now?kind=briefing | place the call now |
| GET | /api/sellers/{sid}/products, /catalogue | products with SKUs and stock / customer catalogue |
| GET/POST | /api/sellers/{sid}/batches | batches / add batch |
| GET | /api/sellers/{sid}/batches/{code} | batch trace: who bought it |
| POST | /api/sellers/{sid}/listing | marketplace listing text (meesho, esaras, ondc, whatsapp) |
| GET | /api/sellers/{sid}/label | pack-label facts |
| GET | /api/sellers/{sid}/orders?status= | orders |
| POST | /api/sellers/{sid}/orders/{oid}/action | same actions as update_order |
| GET | /api/sellers/{sid}/customers, /messages?customer_id= | customers / chat history |
| GET | /api/sellers/{sid}/issues?status= | complaints, approvals, refunds |
| POST | /api/sellers/{sid}/issues/{iid}/decide | same as decide_issue |
| GET | /api/sellers/{sid}/calls, /events | call log with transcripts / activity feed |
| GET | /api/sellers/{sid}/game | XP, level, shop stage, diya streak, badges, today's quests (all computed from real data) |
| POST | /api/sellers/{sid}/orders | an order she took by hand (same rules as the voice tool) |
| POST | /api/sellers/{sid}/stock-count | she counted what is left; newest batches are corrected |
| POST | /api/tts | Sarvam text-to-speech (bulbul:v3, voice kavya), cached in data/speech_cache; 503 = use the phone's voice |
| POST | /api/translate | English server text -> the app's language (Sarvam Translate, cached) |
| POST | /api/sellers/{sid}/voice | the mic button: WAV -> Sarvam speech-to-text -> Didi acts through the same tools as the phone agent -> reply in her language |
| POST | /api/sellers/{sid}/command | the same, typed |
| POST | /api/sellers/{sid}/profile, /availability, /price, /products | settings, pause/resume orders, prices, new products (same rules as the voice tools) |
| POST | /api/sellers/{sid}/customers/{cid}/face | the portrait she picked for a customer |
| POST | /api/demo/reset | put the demo data back to the start (turn off with DIDI_ALLOW_DEMO_RESET=0) |
| POST | /api/jobs/daily | run expiry, reorder and payment reminders now |

Channels: `GET/POST /webhooks/whatsapp`, `POST /webhooks/sarvam` (call results), `POST /sim/customer-message` (simulator).

## The seller app (`frontend/`)

Vite + React. A gamified pixel UI built from `design/index.html` (tokens, components) and the sprites in `design/pixel-art` (made with pixel-art-studio + codixel).

```
cd frontend
npm install
npm run dev        # http://localhost:5173/app/  (proxies /api and /sim to :8000)
npm run build      # writes frontend/dist; FastAPI then serves it at http://localhost:8000/app/
npm run lint
node e2e/clickthrough.mjs http://localhost:8001   # clicks every main button at 360 px and 1440 px
```

The click-through test resets the demo data first and again at the end, so run it only against a test server (a copy of the database), never your real one. Two of its steps make one Sarvam call each.

- **Phone:** five tabs (Aaj, Orders, Maal, Paise, Mera Safar) with the HUD on top. Aaj is the game dashboard: her shop world, level and diya streak, stat tiles, the quest board, Didi's briefing with Suno.
- **Laptop (900 px and up):** sidebar, two-column screens, the dashboard with side panels, and Orders as a New → Packed → Delivered board.
- **Demo** (`/app/#/demo`): chat as a customer on the left, the seller's phone app updates live on the right. **Reset demo** (top right) restores fresh data before presenting.
- **Mic button:** tap, speak in any Indian language ("Meena ka order pack ho gaya", "5 kilo aam ka achar banaya"), Didi does it and answers out loud. Or type.
- **Installable (PWA):** "Add to home screen"; the last data stays visible offline. Buttons that change things need the internet.
- Deep links: `#/orders`, `#/maal`, `#/paise`, `#/safar`, `#/aur/shikayat|grahak|products|calls|settings`.
- **Game rules** (`app/services/game.py`): XP only from real work (calls answered, packed, delivered, batches, payments confirmed, decisions, repeat customers). Levels need real numbers (deliveries, repeat customers, earnings, FSSAI), so they cannot be farmed. Complaints never animate; deciding one gives the same quiet XP whatever she decides. No leaderboards, no game currency.
- **Languages:** all 11. `frontend/src/i18n/en.json` is the source; `uv run python -m scripts.translate_ui` machine-translates it with Sarvam Translate (only changed strings are re-sent; hand edits are kept until the English changes). Server text (briefing, product names, complaints) is translated live and cached.

## Scheduled jobs (Asia/Kolkata)

| When | Job |
|---|---|
| every minute | morning call for each seller whose `call_time` has arrived (not after 12:00) |
| 10:30 | expire batches, reorder reminders, payment reminders (each sent once) |
| 00:05 | expire batches |

## Left to do

- An NGO / SHG coordinator view across sellers.
- The pack label prints in English on purpose (FSSAI labels must be in English or Hindi).
- Hindi strings were hand-checked for the main buttons; the other 9 languages are machine translation and need a native speaker's pass.
- SARVAM_WORKSPACE_API_KEY, so calls are actually dialled (and the voice agent prompt needs a short `setup` call reason for the onboarding call).
- Login (OTP on her phone) before real sellers use it; today any shop is open to anyone with the link.
- A persistent database on the host.
- WhatsApp Cloud API credentials, for real customer chat.
- Later scope: cooked and perishable foods, which code currently refuses (shelf life under 7 days).

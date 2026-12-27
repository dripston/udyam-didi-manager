"""Udyam Didi backend: the business engine behind the voice agent and the WhatsApp assistant.

Run:  uv run uvicorn app.main:app --port 8000
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config, db, limits, scheduler
from .api import backoffice, channels, voice_tools

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # its request lines would print the Telegram bot token


def _seed_if_empty():
    """On a host whose disk is wiped on restart (Render free), boot with the demo shop.
    DIDI_SEED_DEMO=1 turns it on; DIDI_DEMO_PHONE is the demo seller's number (never a real one by default)."""
    if config.env("DIDI_SEED_DEMO") != "1":
        return
    with db.tx() as c:
        if c.execute("SELECT COUNT(*) FROM sellers").fetchone()[0]:
            return
    from scripts.seed_demo import seed
    seed(config.env("DIDI_DEMO_PHONE", "+919000000000"), reset=False)
    logging.getLogger("didi").info("Seeded the demo shop")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from . import backup
    backup.restore()                      # Render wipes the disk on deploy: bring back the saved copy first
    db.init()
    _seed_if_empty()
    backup.mark_dirty()
    backup.start()
    if config.SARVAM_API_KEY and not config.env("DIDI_DISABLE_SCHEDULER"):
        import threading
        from .services import onboarding
        threading.Thread(target=onboarding.warm_translations, daemon=True).start()
    if config.TELEGRAM_BOT_TOKEN and not config.env("DIDI_DISABLE_SCHEDULER"):  # connect before the first customer
        import threading
        from .services import messaging
        threading.Thread(target=messaging.telegram, args=("getMe",), daemon=True).start()
    sched = None if config.env("DIDI_DISABLE_SCHEDULER") else scheduler.start()
    yield
    if sched:
        sched.shutdown(wait=False)
    backup.stop()


app = FastAPI(title="Udyam Didi", version="1.0", lifespan=lifespan,
              description="AI business manager for women who make home food products.")
app.middleware("http")(limits.limit_costly)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(voice_tools.router)
app.include_router(channels.router)
app.include_router(backoffice.router)


# The seller app (frontend/dist, built with `npm run build`) is served at /app
_DIST = config.ROOT / "frontend" / "dist"
if _DIST.exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/app", StaticFiles(directory=_DIST, html=True), name="app")


@app.get("/")
def health():
    from .services import messaging, sarvam_calls
    return {"ok": True, "service": "udyam-didi",
            "whatsapp": "live" if messaging.whatsapp_enabled() else "simulated",
            "sarvam_calls": "live" if sarvam_calls.platform_enabled() else "not configured"}

"""Settings, read once from .env."""
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

TZ = ZoneInfo("Asia/Kolkata")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


SARVAM_API_KEY = env("SARVAM_API_KEY")
LLM_MODEL = env("DIDI_LLM_MODEL", "sarvam-105b")          # thinks first: customer chats (safety), listings
# no hidden "thinking": ~0.3 s instead of ~2 s. Used where she is waiting on a live voice reply.
LLM_FAST_MODEL = env("DIDI_LLM_FAST_MODEL", "sarvam-105b-conversations")
DIDI_TOOL_KEY = env("DIDI_TOOL_KEY", "change-me-didi-key")
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL")
DB_PATH = Path(env("DIDI_DB_PATH", str(ROOT / "data" / "didi.db")))
DATABASE_URL = env("DATABASE_URL")
MAKE_DAYS = int(env("DIDI_MAKE_DAYS", "2"))                      # made-to-order: ready in this many days
PRODUCTION_CALL_DELAY = int(env("DIDI_PRODUCTION_CALL_DELAY", "40"))  # seconds to gather orders before calling her            # Render Postgres: holds a copy of the SQLite file (app/backup.py)

# Sarvam Voice Agents platform (outbound calls + inbound caller lookup)
SARVAM_WORKSPACE_API_KEY = env("SARVAM_WORKSPACE_API_KEY")
SARVAM_ORG_ID = env("SARVAM_ORG_ID")
SARVAM_WORKSPACE_ID = env("SARVAM_WORKSPACE_ID")
SARVAM_AGENT_ID = env("SARVAM_AGENT_ID")
SARVAM_AGENT_VERSION = env("SARVAM_AGENT_VERSION")
SARVAM_CONNECTION_ID = env("SARVAM_CONNECTION_ID")
SARVAM_AGENT_PHONE = env("SARVAM_AGENT_PHONE")
SARVAM_DEPLOYMENT_ID = env("SARVAM_DEPLOYMENT_ID")

# WhatsApp Cloud API
WHATSAPP_TOKEN = env("WHATSAPP_TOKEN")
WHATSAPP_PHONE_NUMBER_ID = env("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_VERIFY_TOKEN = env("WHATSAPP_VERIFY_TOKEN", "didi-verify")
WHATSAPP_APP_SECRET = env("WHATSAPP_APP_SECRET")           # checks that a webhook call really comes from Meta
WHATSAPP_SELLER_ID = env("WHATSAPP_SELLER_ID", "lakshmi")  # whose shop the WhatsApp number belongs to
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")             # from @BotFather
TELEGRAM_SELLER_ID = env("TELEGRAM_SELLER_ID", WHATSAPP_SELLER_ID)  # whose shop the bot sells for

# Business rules that are not per-seller
MIN_SHELF_DAYS_AT_SALE = 3      # never sell a batch that expires within this many days
LOW_STOCK_DAYS = 5              # plan a new batch when stock covers fewer days than this
TARGET_COVER_DAYS = 21          # a new batch should cover about this many days of sales
SELL_RATE_WINDOW_DAYS = 14      # days of history used to estimate the selling rate
EXPIRY_WARNING_DAYS = 7         # mention batches expiring within this many days
PAYMENT_OVERDUE_DAYS = 3        # unpaid orders older than this get a reminder

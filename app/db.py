"""SQLite storage. Plain SQL keeps every business rule visible in the services."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS sellers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL DEFAULT 'Hindi',
    village TEXT,
    upi_id TEXT,
    fssai_number TEXT,
    call_time TEXT NOT NULL DEFAULT '08:00',
    paused_until TEXT,
    bulk_order_limit_packs INTEGER NOT NULL DEFAULT 12,
    bulk_min_packs INTEGER NOT NULL DEFAULT 5,
    max_discount_pct REAL NOT NULL DEFAULT 5,
    delivery_note TEXT,
    delivery_fee REAL NOT NULL DEFAULT 0,
    wa_phone_number_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL REFERENCES sellers(id),
    name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT 'kg',
    shelf_life_days INTEGER NOT NULL,
    max_batch_qty REAL NOT NULL DEFAULT 10,
    reorder_days INTEGER NOT NULL DEFAULT 30,
    ingredients TEXT,
    allergens TEXT,
    perishable INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS skus (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    label TEXT NOT NULL,
    qty REAL NOT NULL,
    price REAL NOT NULL,
    min_price REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    material TEXT NOT NULL,
    qty_per_unit REAL NOT NULL,
    unit TEXT NOT NULL,
    cost_per_unit REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    code TEXT NOT NULL UNIQUE,
    made_on TEXT NOT NULL,
    best_before TEXT NOT NULL,
    qty_made REAL NOT NULL,
    qty_left REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    note TEXT
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL REFERENCES sellers(id),
    name TEXT,
    phone TEXT NOT NULL,
    language TEXT,
    address TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (seller_id, phone)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL REFERENCES sellers(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL DEFAULT 'confirmed',
    channel TEXT NOT NULL DEFAULT 'whatsapp',
    delivery_mode TEXT NOT NULL DEFAULT 'pickup',
    due_date TEXT NOT NULL,
    total REAL NOT NULL,
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    paid_at TEXT,
    replacement_of INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    packs INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    line_total REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS allocations (
    id INTEGER PRIMARY KEY,
    order_item_id INTEGER NOT NULL REFERENCES order_items(id),
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    qty REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL REFERENCES sellers(id),
    type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'normal',
    status TEXT NOT NULL DEFAULT 'open',
    order_id INTEGER,
    customer_id INTEGER,
    batch_id INTEGER,
    description TEXT NOT NULL,
    payload TEXT,
    resolution TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL,
    customer_id INTEGER,
    direction TEXT NOT NULL,
    text TEXT NOT NULL,
    status TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'chat',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tg_chats (
    chat_id TEXT PRIMARY KEY,
    seller_id TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_drafts (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL,
    customer_id INTEGER NOT NULL,
    payload TEXT NOT NULL,
    summary TEXT NOT NULL,
    total REAL NOT NULL,
    after_message_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    ref TEXT NOT NULL,
    kind TEXT NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt_id TEXT,
    interaction_id TEXT,
    duration REAL,
    summary TEXT,
    transcript TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    seller_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    read_back INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scheme_profiles (
    seller_id TEXT PRIMARY KEY,
    data TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scheme_results (
    seller_id TEXT NOT NULL,
    scheme_id TEXT NOT NULL,
    eligible INTEGER NOT NULL,
    failed_rules TEXT NOT NULL,
    missing TEXT NOT NULL,
    rules_version TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    PRIMARY KEY (seller_id, scheme_id)
);
CREATE TABLE IF NOT EXISTS fssai_applications (
    seller_id TEXT PRIMARY KEY,
    reg_type TEXT,
    turnover INTEGER,
    documents TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'not_started',
    applied_on TEXT,
    last_reminder TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_seller ON orders(seller_id, status);
CREATE INDEX IF NOT EXISTS idx_messages_customer ON messages(customer_id, id);
CREATE INDEX IF NOT EXISTS idx_alloc_batch ON allocations(batch_id);
"""


def now() -> datetime:
    return datetime.now(config.TZ)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def today() -> date:
    return now().date()


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx():
    """One transaction: commit on success, roll back on any error."""
    conn = connect()
    try:
        yield conn
        dirty = conn.total_changes > 0
        conn.commit()
        if dirty:
            from . import backup
            backup.mark_dirty()
    except Exception as e:
        # Some refusals still record something (e.g. a bulk order waiting for her approval).
        if getattr(e, "commit_before_raise", False):
            conn.commit()
            from . import backup
            backup.mark_dirty()
        else:
            conn.rollback()
        raise
    finally:
        conn.close()


MIGRATIONS = [
    "ALTER TABLE customers ADD COLUMN face TEXT",     # portrait the seller picked for this customer
    "ALTER TABLE order_items ADD COLUMN to_make_qty REAL NOT NULL DEFAULT 0",  # ordered beyond stock: still to cook
    "ALTER TABLE batches ADD COLUMN created_at TEXT",   # when it was recorded (a correction must be the latest one)
]


def init() -> None:
    with tx() as conn:
        conn.executescript(SCHEMA)
        for m in MIGRATIONS:
            try:
                conn.execute(m)
            except sqlite3.OperationalError:          # already applied
                pass


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def row(cur) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


def log_event(conn, seller_id: str, kind: str, text: str) -> None:
    """Audit trail. Kind 'promise' entries are read back to the seller on her next call."""
    conn.execute(
        "INSERT INTO events (seller_id, kind, text, created_at) VALUES (?,?,?,?)",
        (seller_id, kind, text, now_iso()),
    )


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)

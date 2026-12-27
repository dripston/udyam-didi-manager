"""Phone calls to the seller through the Sarvam Voice Agents platform.

Outbound: POST apps.sarvam.ai/api/outbounds/v1/orgs/{org}/workspaces/{ws}/outbounds
Inbound lookup: a deployment cohort maps her phone number to her seller_id, so when she calls
Didi the agent already knows whose business it is.

Without platform credentials, calls are recorded as 'pending' so the scheduler and the
dashboard still work, and a call can be placed by hand from the Sarvam console.
"""
import logging
import re

import httpx

from .. import config
from ..db import now_iso

log = logging.getLogger("didi.calls")
APPS = "https://apps.sarvam.ai/api"
DEMO_NUMBER = re.compile(r"^\+91(9000000\d{3}|98000001\d{2})$")   # +919000000000, demo personas


def platform_enabled() -> bool:
    return all([config.SARVAM_WORKSPACE_API_KEY, config.SARVAM_ORG_ID, config.SARVAM_WORKSPACE_ID,
                config.SARVAM_AGENT_ID, config.SARVAM_AGENT_VERSION, config.SARVAM_CONNECTION_ID,
                config.SARVAM_AGENT_PHONE])


def _headers() -> dict:
    return {"X-API-Key": config.SARVAM_WORKSPACE_API_KEY, "Content-Type": "application/json"}


def place_call(conn, seller: dict, kind: str, reason: str = "", note: str = "") -> dict:
    """kind: briefing (morning) | urgent (health complaint) | setup | inbound (she wants to talk) |
    production (cook for orders). note reaches the agent as call_note, so it can speak at once."""
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO calls (seller_id, kind, status, summary, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (seller["id"], kind, "pending", reason or None, ts, ts))
    call_id = cur.lastrowid
    if DEMO_NUMBER.match(seller["phone"] or ""):        # the demo shop's made-up numbers: never dial, never pay
        conn.execute("UPDATE calls SET status='skipped', summary='demo number, not dialled' WHERE id=?", (call_id,))
        return {"call_id": call_id, "status": "skipped", "note": "demo number"}
    if not platform_enabled():
        log.info("Call %s (%s) for %s recorded; Sarvam platform not configured", call_id, kind, seller["id"])
        return {"call_id": call_id, "status": "pending", "note": "platform not configured"}

    body = {
        "app_config": {
            "app_id": config.SARVAM_AGENT_ID,
            "app_version": int(config.SARVAM_AGENT_VERSION),
            "connection_config": {"connection_id": config.SARVAM_CONNECTION_ID,
                                  "agent_phone_number": config.SARVAM_AGENT_PHONE},
            "agent_variables": {"seller_id": seller["id"], "seller_name": seller["name"],
                                "call_reason": kind, "call_note": note},
            "app_overrides": {"initial_language_name": seller["language"]},
        },
        "user_config": {"user_phone_number": seller["phone"]},
    }
    if config.PUBLIC_BASE_URL:
        body["webhook_config"] = {"url": f"{config.PUBLIC_BASE_URL}/webhooks/sarvam",
                                  "metadata": {"call_id": call_id, "seller_id": seller["id"]}}
    url = f"{APPS}/outbounds/v1/orgs/{config.SARVAM_ORG_ID}/workspaces/{config.SARVAM_WORKSPACE_ID}/outbounds"
    try:
        r = httpx.post(url, headers=_headers(), json=body, timeout=20)
        if r.status_code < 300:
            attempt = r.json().get("attempt_id")
            conn.execute("UPDATE calls SET status='dialling', attempt_id=?, updated_at=? WHERE id=?",
                         (attempt, now_iso(), call_id))
            return {"call_id": call_id, "status": "dialling", "attempt_id": attempt}
        log.warning("Outbound call failed %s: %s", r.status_code, r.text[:300])
        conn.execute("UPDATE calls SET status='failed', summary=?, updated_at=? WHERE id=?",
                     (f"HTTP {r.status_code}: {r.text[:200]}", now_iso(), call_id))
        return {"call_id": call_id, "status": "failed", "error": r.text[:200]}
    except httpx.HTTPError as e:
        conn.execute("UPDATE calls SET status='failed', summary=?, updated_at=? WHERE id=?",
                     (str(e)[:200], now_iso(), call_id))
        return {"call_id": call_id, "status": "failed", "error": str(e)}


def register_inbound_caller(seller: dict) -> str:
    """Tell the inbound deployment that this phone number belongs to this seller, so when she dials
    Didi the call opens on her own shop. (Sarvam's streaming route refuses deployments, so this
    uploads a one-row CSV plus its column mapping.)"""
    if not (platform_enabled() and config.SARVAM_DEPLOYMENT_ID) or DEMO_NUMBER.match(seller["phone"]):
        return "skipped"
    import csv, io, json
    url = (f"{APPS}/scheduling/v1/orgs/{config.SARVAM_ORG_ID}/workspaces/{config.SARVAM_WORKSPACE_ID}"
           f"/deployments/{config.SARVAM_DEPLOYMENT_ID}/cohorts/upload")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["phone", "seller_id", "seller_name", "call_reason", "language"])
    w.writerow([seller["phone"], seller["id"], seller["name"], "inbound", seller.get("language") or "Hindi"])
    mapping = {"phone_number": {"column_name": "phone", "country_code": "IN"},
               "app_variables": {"seller_id": {"column_name": "seller_id", "required": True},
                                 "seller_name": {"column_name": "seller_name", "required": True},
                                 "call_reason": {"column_name": "call_reason"}},
               "app_overrides": {"initial_language_name": {"column_name": "language"}}}
    headers = {k: v for k, v in _headers().items() if k.lower() != "content-type"}
    try:
        r = httpx.post(url, headers=headers, timeout=20, data={"name": f"seller-{seller['id']}"[:50]},
                       files={"cohort_file": ("seller.csv", buf.getvalue(), "text/csv"),
                              "cohort_transformation_file": ("mapping.json", json.dumps(mapping), "application/json")})
        return "registered" if r.status_code < 300 else f"failed: {r.status_code} {r.text[:150]}"
    except httpx.HTTPError as e:
        return f"failed: {e}"

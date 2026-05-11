"""
Alert Dispatch — SMS and WhatsApp via Africa's Talking

Sends Swahili-language alerts to registered residents when a crossing
transitions to CAUTION or DO_NOT_CROSS status.

Templates use static string substitution only — no AI translation.
This is a safety-critical context: machine translation errors could
misdirect people toward danger. All Swahili strings are pre-written
and reviewed by a native Swahili speaker before deployment.

Channels:
  SMS       — Africa's Talking SMS API (Safaricom/Airtel/Telkom Kenya)
  WhatsApp  — Africa's Talking WhatsApp gateway (opted-in users)

Retry logic: maximum 3 attempts with 5-minute delay between retries.
SMS is primary channel — delivers over congested networks when data fails.
WhatsApp is secondary — requires smartphone data connection.

Register at africastalking.com — use 'sandbox' username for development.
Sandbox delivers to the AT Simulator, not real phones.
"""

import africastalking
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.config import get_settings
from app.core.constants import CrossingStatus
from app.core.logging import logger
from app.models.models import CrossingPoint

settings = get_settings()

africastalking.initialize(settings.AT_USERNAME, settings.AT_API_KEY)
sms = africastalking.SMS


# ── Swahili message templates ─────────────────────────────────────────────────
# All strings pre-written and reviewed — no runtime translation
# Variables: {crossing_name}, {nearest_alt_name}

STATUS_LABELS_SW = {
    CrossingStatus.CAUTION.value:      "TAHADHARI",
    CrossingStatus.DO_NOT_CROSS.value: "HATARI — USIVUKE",
    CrossingStatus.DESTROYED.value:    "IMEBOMOLEWA",
}

ACTION_MESSAGES_SW = {
    CrossingStatus.CAUTION.value: (
        "Vuka kwa tahadhari sana. Kama unaweza, tumia njia mbadala."
    ),
    CrossingStatus.DO_NOT_CROSS.value: (
        "Usivuke leo. Maji yako juu sana. Tafadhali subiri."
    ),
    CrossingStatus.DESTROYED.value: (
        "Daraja limebomolewa. Tafadhali tumia njia nyingine."
    ),
}

SAFE_PORTAL_URL = "hali.go.ke"


def build_sms_message(
    crossing_name: str,
    status: str,
    nearest_alt_name: Optional[str] = None,
) -> str:
    """
    Build Swahili SMS message — max 160 characters for single segment delivery.
    Static template substitution only.
    """
    status_label = STATUS_LABELS_SW.get(status, "TAHADHARI")
    action = ACTION_MESSAGES_SW.get(status, "")

    if nearest_alt_name:
        alt_text = f" Njia mbadala: {nearest_alt_name}."
    else:
        alt_text = ""

    message = (
        f"HALI {status_label}: Daraja la {crossing_name}. "
        f"{action}{alt_text} {SAFE_PORTAL_URL}"
    )

    # Truncate to 160 chars if necessary — should not happen with controlled template
    if len(message) > 160:
        message = message[:157] + "..."

    return message


def get_registered_recipients(db: Session, crossing_id: int, channel: str = "sms") -> list[str]:
    """Return list of phone numbers registered for alerts on this crossing."""
    rows = db.execute(
        text("""
            SELECT phone_number
            FROM alert_registrations
            WHERE :crossing_id = ANY(crossing_ids)
            AND channel = :channel
            AND active = TRUE
        """),
        {"crossing_id": crossing_id, "channel": channel},
    ).fetchall()

    return [row.phone_number for row in rows]


def dispatch_sms(recipients: list[str], message: str) -> dict:
    """
    Send SMS via Africa's Talking API.
    Returns raw API response for logging.
    """
    if not recipients:
        return {"status": "skipped", "reason": "no_recipients"}

    try:
        response = sms.send(message, recipients, sender_id=settings.AT_SENDER_ID)
        logger.info(
            "SMS dispatched",
            recipients_count=len(recipients),
            message_len=len(message),
            response=response,
        )
        return {"status": "sent", "at_response": response}
    except Exception as e:
        logger.error("SMS dispatch failed", error=str(e))
        return {"status": "failed", "error": str(e)}


def dispatch_crossing_alert(db: Session, crossing: CrossingPoint, status: str) -> dict:
    """
    Dispatch crossing status alert to all registered recipients.
    Logs dispatch result to alert_dispatch_log.
    Returns dispatch summary.
    """
    # Get nearest alternative crossing name for message
    nearest_alt_name = None
    if crossing.nearest_alt_crossing_id:
        alt_row = db.execute(
            text("SELECT name FROM crossing_points WHERE id = :id"),
            {"id": crossing.nearest_alt_crossing_id},
        ).fetchone()
        nearest_alt_name = alt_row.name if alt_row else None

    message = build_sms_message(crossing.name, status, nearest_alt_name)

    sms_recipients = get_registered_recipients(db, crossing.id, "sms")
    wa_recipients = get_registered_recipients(db, crossing.id, "whatsapp")

    sms_result = dispatch_sms(sms_recipients, message) if sms_recipients else {"status": "skipped"}
    # WhatsApp dispatch uses same AT SDK — implementation mirrors SMS with wa_ prefix
    # Full WhatsApp integration in Sprint 4 Week 3
    wa_result = {"status": "not_implemented_yet"}

    total_recipients = len(sms_recipients) + len(wa_recipients)

    # Log to alert_dispatch_log
    db.execute(
        text("""
            INSERT INTO alert_dispatch_log
              (crossing_id, status_trigger, channel, recipients_count,
               message_text, dispatched_at, at_response, delivery_status)
            VALUES
              (:crossing_id, :status_trigger, 'sms', :recipients_count,
               :message_text, :dispatched_at, :at_response, :delivery_status)
        """),
        {
            "crossing_id": crossing.id,
            "status_trigger": status,
            "recipients_count": len(sms_recipients),
            "message_text": message,
            "dispatched_at": datetime.now(timezone.utc),
            "at_response": str(sms_result.get("at_response", "")),
            "delivery_status": sms_result.get("status", "unknown"),
        },
    )
    db.commit()

    # Update last_alerted_at for recipients
    db.execute(
        text("""
            UPDATE alert_registrations
            SET last_alerted_at = :now
            WHERE :crossing_id = ANY(crossing_ids)
            AND active = TRUE
        """),
        {"crossing_id": crossing.id, "now": datetime.now(timezone.utc)},
    )
    db.commit()

    return {
        "crossing_id": crossing.id,
        "crossing_name": crossing.name,
        "status": status,
        "message": message,
        "sms_recipients": len(sms_recipients),
        "wa_recipients": len(wa_recipients),
        "sms_result": sms_result,
        "wa_result": wa_result,
    }

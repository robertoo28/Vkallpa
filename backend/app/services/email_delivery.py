from __future__ import annotations

import logging
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

from bson import ObjectId

from ..core.mongo import get_email_outbox_collection
from ..core.settings import settings

EMAIL_STATUS_FAILED = "failed"
EMAIL_STATUS_QUEUED = "queued"
EMAIL_STATUS_SENT = "sent"

logger = logging.getLogger(__name__)


def deliver_email_if_enabled(email_id: ObjectId) -> None:
    """Send a queued email through SMTP when delivery is enabled."""
    if not settings.smtp_enabled:
        return

    email_outbox = get_email_outbox_collection()
    email_doc = email_outbox.find_one({"_id": email_id})
    if email_doc is None:
        return

    try:
        _send_email(email_doc)
    except (OSError, smtplib.SMTPException) as exc:
        logger.exception("SMTP email delivery failed")
        _mark_email_failed(email_id, str(exc))
        return

    _mark_email_sent(email_id)


def _send_email(email_doc: dict[str, Any]) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_from_email
    message["To"] = str(email_doc["recipient"])
    message["Subject"] = str(email_doc["subject"])
    message.set_content(str(email_doc["body"]))

    with smtplib.SMTP(
        settings.smtp_host,
        settings.smtp_port,
        timeout=settings.smtp_timeout_seconds,
    ) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_username is not None:
            smtp.login(settings.smtp_username, settings.smtp_password or "")
        smtp.send_message(message)


def _mark_email_sent(email_id: ObjectId) -> None:
    now = _utcnow()
    get_email_outbox_collection().update_one(
        {"_id": email_id},
        {
            "$set": {
                "status": EMAIL_STATUS_SENT,
                "sent_at": now,
                "updated_at": now,
                "last_error": None,
            },
            "$inc": {"attempts": 1},
        },
    )


def _mark_email_failed(email_id: ObjectId, error: str) -> None:
    now = _utcnow()
    get_email_outbox_collection().update_one(
        {"_id": email_id},
        {
            "$set": {
                "status": EMAIL_STATUS_FAILED,
                "last_error": error,
                "updated_at": now,
            },
            "$inc": {"attempts": 1},
        },
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

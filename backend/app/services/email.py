"""Email goes through an outbox. With EMAIL_ENABLED and SMTP configured it is sent; otherwise it
stays in the outbox for the documented development flow (`taskflow outbox`)."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import utcnow
from app.db.models import EmailOutbox

logger = logging.getLogger(__name__)


def queue(db: Session, to: str, subject: str, body: str) -> EmailOutbox:
    msg = EmailOutbox(to_email=to, subject=subject, body=body, status="pending")
    db.add(msg)
    db.flush()
    return msg


def deliver(db: Session, msg: EmailOutbox) -> None:
    s = get_settings()
    if not s.email_enabled or not s.smtp_host:
        msg.status = "held"  # development: read it with `taskflow outbox`
        return
    em = EmailMessage()
    em["From"], em["To"], em["Subject"] = s.smtp_from, msg.to_email, msg.subject
    em.set_content(msg.body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_username and s.smtp_password:
                smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
            smtp.send_message(em)
        msg.status, msg.sent_at = "sent", utcnow()
    except (OSError, smtplib.SMTPException):
        logger.exception("email delivery failed", extra={"outbox_id": msg.id})
        msg.status = "failed"


def send(db: Session, to: str, subject: str, body: str) -> None:
    deliver(db, queue(db, to, subject, body))

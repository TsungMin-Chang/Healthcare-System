"""Email worker: sends the emails queued in `email_outbox` (RT-008).

1. `NotificationRepository.notify` queues an email in the same transaction as the patient's
   notification, so only committed notifications are ever emailed.
2. This worker claims pending rows (and failed ones, at most 5 tries, 30 seconds apart) with
   `FOR UPDATE SKIP LOCKED`, sends each over one SMTP connection, and marks it `sent` or `failed`.

Run: `python -m app.workers email` (compose service `email-worker`, profile `workers`).
Locally SMTP_HOST=mailpit: nothing leaves the machine; read the mails at http://localhost:8025.
"""

import logging
import signal
import smtplib
import time
from collections.abc import Callable
from email.message import EmailMessage
from types import FrameType

from sqlalchemy import Engine, text

from app.core.config import Settings, get_settings
from app.core.database import create_db_engine

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


class EmailSender:
    def __init__(self, engine: Engine, settings: Settings,
                 smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP) -> None:
        self._engine = engine
        self._settings = settings
        self._smtp_factory = smtp_factory   # replaceable in tests
        self._stopping = False

    def stop(self, *_: object) -> None:
        self._stopping = True

    def _connect(self) -> smtplib.SMTP:
        s = self._settings
        smtp = self._smtp_factory(s.smtp_host, s.smtp_port, timeout=10)
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_username:
            smtp.login(s.smtp_username, s.smtp_password.get_secret_value() if s.smtp_password else "")
        return smtp

    def _message(self, row) -> EmailMessage:
        message = EmailMessage()
        message["From"] = self._settings.email_from
        message["To"] = row.to_address
        message["Subject"] = row.subject
        message["X-Notification-Id"] = str(row.notification_id)   # lets support find the notification
        message.set_content(row.body)
        return message

    def process_batch(self) -> int:
        """Send up to `email_batch_size` queued emails; returns how many were claimed."""
        if not self._settings.smtp_host:
            return 0
        with self._engine.begin() as pg:
            rows = pg.execute(text("""
                SELECT email_id, notification_id, to_address, subject, body
                  FROM email_outbox
                 WHERE status = 'pending'
                    OR (status = 'failed' AND attempts < :max AND updated_at <= now() - interval '30 seconds')
                 ORDER BY email_id
                 LIMIT :n
                 FOR UPDATE SKIP LOCKED
            """), {"max": MAX_ATTEMPTS, "n": self._settings.email_batch_size}).all()
            if not rows:
                return 0
            try:
                smtp = self._connect()
            except (OSError, smtplib.SMTPException) as exc:   # server down: every row waits for the next try
                pg.execute(text("""
                    UPDATE email_outbox SET status = 'failed', attempts = attempts + 1, last_error = :err,
                           updated_at = clock_timestamp()
                     WHERE email_id = ANY(:ids)
                """), {"err": f"connect: {exc}"[:500], "ids": [r.email_id for r in rows]})
                return len(rows)
            with smtp:
                for row in rows:
                    try:
                        smtp.send_message(self._message(row))
                        status, error = "sent", None
                    except (OSError, smtplib.SMTPException) as exc:
                        status, error = "failed", str(exc)[:500]
                    pg.execute(text("""
                        UPDATE email_outbox
                           SET status = :status, attempts = attempts + 1, last_error = :err,
                               sent_at = CASE WHEN :status = 'sent' THEN clock_timestamp() END,
                               updated_at = clock_timestamp()
                         WHERE email_id = :id
                    """), {"status": status, "err": error, "id": row.email_id})
            return len(rows)

    def run_forever(self) -> None:
        while not self._stopping:
            if self.process_batch() == 0:
                time.sleep(self._settings.email_poll_seconds)


def main() -> None:
    settings = get_settings()
    if not settings.smtp_host:
        log.warning("SMTP_HOST is not set: emails stay queued in email_outbox; exiting")
        return
    engine = create_db_engine(settings)
    worker = EmailSender(engine, settings)

    def _handle_signal(signum: int, frame: FrameType | None) -> None:
        worker.stop()

    signal.signal(signal.SIGTERM, _handle_signal)
    try:
        log.info("email worker started (SMTP %s:%s, poll every %.1fs)", settings.smtp_host, settings.smtp_port,
                 settings.email_poll_seconds)
        worker.run_forever()
    finally:
        engine.dispose()

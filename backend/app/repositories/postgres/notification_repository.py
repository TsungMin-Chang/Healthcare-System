"""PostgreSQL repository for `notification`.

Requirements: RT-011, RT-012

A notification goes to a login (`app_user`), so a patient, doctor or crew member without an
account gets none; `notify` then returns 0.
"""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page

NOTIFICATION_SELECT = (
    "SELECT notification_id, recipient_user_id, appointment_id, kind, payload, created_at, read_at, response "
    "FROM notification"
)


class NotificationRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ who receives it
    def user_of_patient(self, patient_id: int) -> int | None:
        return self.session.execute(
            text("SELECT user_id FROM app_user WHERE patient_id = :p AND is_active"), {"p": patient_id}
        ).scalar_one_or_none()

    def user_of_doctor(self, doctor_id: int) -> int | None:
        return self.session.execute(
            text("SELECT user_id FROM app_user WHERE doctor_id = :d AND is_active"), {"d": doctor_id}
        ).scalar_one_or_none()

    def crew_users_of_car(self, patrol_car_id: int, start: datetime, end: datetime) -> list[int]:
        """Logins of the crew on shift on the car at any time in [start, end)."""
        return list(self.session.execute(
            text("""
                SELECT DISTINCT u.user_id
                  FROM car_crew_assignment AS shift
                  JOIN app_user AS u ON u.crew_member_id = shift.crew_member_id AND u.is_active
                 WHERE shift.patrol_car_id = :car
                   AND tstzrange(shift.shift_start, shift.shift_end) && tstzrange(:s, :e)
                 ORDER BY u.user_id
            """),
            {"car": patrol_car_id, "s": start, "e": end},
        ).scalars())

    # ------------------------------------------------------------ write
    def notify(self, user_id: int | None, kind: str, payload: dict[str, Any], appointment_id: int | None = None) -> int:
        """Write one notification; returns 1, or 0 when the person has no login."""
        if user_id is None:
            return 0
        self.session.execute(
            text("INSERT INTO notification (recipient_user_id, appointment_id, kind, payload) "
                 "VALUES (:u, :a, :k, CAST(:p AS jsonb))"),
            {"u": user_id, "a": appointment_id, "k": kind, "p": json.dumps(payload, default=str)},
        )
        return 1

    def answer(self, notification_id: int, response: str | None, mark_read: bool, result: dict[str, Any] | None) -> None:
        """Mark read and/or store the RT-012 answer; `result` is merged into the payload (`||` on jsonb)."""
        self.session.execute(
            text("""
                UPDATE notification
                   SET read_at = CASE WHEN :mark_read THEN coalesce(read_at, now()) ELSE read_at END,
                       response = coalesce(CAST(:response AS text), response),
                       payload = payload || CAST(:result AS jsonb),
                       updated_at = now()
                 WHERE notification_id = :id
            """),
            {"id": notification_id, "mark_read": mark_read, "response": response,
             "result": json.dumps(result or {}, default=str)},
        )

    # ------------------------------------------------------------ read
    def get(self, notification_id: int, *, for_update: bool = False) -> Row | None:
        lock = " FOR UPDATE" if for_update else ""
        return self.session.execute(
            text(f"{NOTIFICATION_SELECT} WHERE notification_id = :id{lock}"), {"id": notification_id}
        ).one_or_none()

    def search(self, user_id: int, unread_only: bool, limit: int, offset: int) -> tuple[list[Row], int]:
        where = ["recipient_user_id = :user"]
        if unread_only:
            where.append("read_at IS NULL")
        return fetch_page(self.session, NOTIFICATION_SELECT, where, {"user": user_id},
                          "created_at DESC, notification_id DESC", limit, offset)

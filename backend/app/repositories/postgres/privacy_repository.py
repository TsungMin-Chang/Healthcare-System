"""PostgreSQL repository for `privacy_notice`, `notice_ack`.

Requirements: DM-008
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository


class PrivacyRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def list_notices(self) -> list[Row]:
        """All published notice versions, newest first."""
        return list(
            self.session.execute(
                text(
                    "SELECT notice_version, body, published_at "
                    "FROM privacy_notice "
                    "ORDER BY notice_version DESC"
                )
            ).all()
        )

    def latest_version(self) -> int | None:
        """The newest notice version (the first one `list_notices` returns), or None if there is none."""
        return self.session.execute(text("SELECT max(notice_version) FROM privacy_notice")).scalar_one()

    def get_notice(self, notice_version: int) -> Row | None:
        """One notice version, or None if it does not exist."""
        return self.session.execute(
            text(
                "SELECT notice_version, body, published_at "
                "FROM privacy_notice "
                "WHERE notice_version = :notice_version"
            ),
            {"notice_version": notice_version},
        ).first()

    def insert_notice(self, body: str) -> Row:
        """Publish a new version: the number is the current highest version + 1."""
        return self.session.execute(
            text(
                "INSERT INTO privacy_notice (notice_version, body) "
                "SELECT COALESCE(MAX(notice_version), 0) + 1, :body FROM privacy_notice "
                "RETURNING notice_version, body, published_at"
            ),
            {"body": body},
        ).one()

    def insert_ack(self, patient_id: int, notice_version: int) -> Row | None:
        """Record the acknowledgement. Returns None if the patient already acknowledged this version."""
        return self.session.execute(
            text(
                "INSERT INTO notice_ack (patient_id, notice_version) "
                "VALUES (:patient_id, :notice_version) "
                "ON CONFLICT (patient_id, notice_version) DO NOTHING "
                "RETURNING ack_id, patient_id, notice_version, acknowledged_at"
            ),
            {"patient_id": patient_id, "notice_version": notice_version},
        ).first()
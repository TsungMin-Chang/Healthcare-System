"""PostgreSQL repository for `backup_log`.

Requirements: DM-009

Append-only (FR v4; the API's role may not UPDATE or DELETE it): one row per backup, written once
when the backup has finished, with its start and end time and the result ('ok' or 'failed').
"""

from datetime import datetime

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

COLUMNS = "backup_id, started_at, finished_at, target_uri, size_bytes, checksum, status"


class BackupRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def record(
        self, started_at: datetime, finished_at: datetime, target_uri: str, status: str,
        size_bytes: int | None, checksum: str | None,
    ) -> Row:
        return self.session.execute(
            text(
                "INSERT INTO backup_log (started_at, finished_at, target_uri, size_bytes, checksum, status)"
                " VALUES (:started_at, :finished_at, :target_uri, :size_bytes, :checksum, :status)"
                f" RETURNING {COLUMNS}"
            ),
            {
                "started_at": started_at, "finished_at": finished_at, "target_uri": target_uri,
                "size_bytes": size_bytes, "checksum": checksum, "status": status,
            },
        ).one()

    def get(self, backup_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {COLUMNS} FROM backup_log WHERE backup_id = :backup_id"), {"backup_id": backup_id}
        ).first()

    def latest_ok(self) -> Row | None:
        return self.session.execute(
            text(f"SELECT {COLUMNS} FROM backup_log WHERE status = 'ok' ORDER BY backup_id DESC LIMIT 1")
        ).first()

    def list_page(self, limit: int, offset: int) -> list[Row]:
        return list(
            self.session.execute(
                text(f"SELECT {COLUMNS} FROM backup_log ORDER BY backup_id DESC LIMIT :limit OFFSET :offset"),
                {"limit": limit, "offset": offset},
            )
        )

    def count(self) -> int:
        return self.session.execute(text("SELECT count(*) FROM backup_log")).scalar_one()

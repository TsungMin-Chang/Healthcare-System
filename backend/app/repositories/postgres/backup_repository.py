"""PostgreSQL repository for `backup_log`.

Requirements: DM-009

One row per backup: inserted as 'running' when it starts, finished once as 'ok' or 'failed'.
"""

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository

COLUMNS = "backup_id, started_at, finished_at, target_uri, size_bytes, checksum, status"


class BackupRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def running_exists(self) -> bool:
        """A backup started in the last hour is still running (older 'running' rows are crashed runs)."""
        sql = text(
            "SELECT EXISTS (SELECT 1 FROM backup_log "
            "WHERE status = 'running' AND started_at > now() - interval '1 hour')"
        )
        return self.session.execute(sql).scalar_one()

    def start(self, target_uri: str) -> Row:
        sql = text(
            "INSERT INTO backup_log (started_at, target_uri, status) "
            "VALUES (now(), :target_uri, 'running') "
            f"RETURNING {COLUMNS}"
        )
        return self.session.execute(sql, {"target_uri": target_uri}).one()

    def finish(self, backup_id: int, status: str, size_bytes: int | None, checksum: str | None) -> Row:
        sql = text(
            "UPDATE backup_log "
            "SET finished_at = clock_timestamp(), status = :status, size_bytes = :size_bytes, checksum = :checksum "
            "WHERE backup_id = :backup_id "
            f"RETURNING {COLUMNS}"
        )
        params = {"backup_id": backup_id, "status": status, "size_bytes": size_bytes, "checksum": checksum}
        return self.session.execute(sql, params).one()

    def get(self, backup_id: int) -> Row | None:
        sql = text(f"SELECT {COLUMNS} FROM backup_log WHERE backup_id = :backup_id")
        return self.session.execute(sql, {"backup_id": backup_id}).first()

    def latest_ok(self) -> Row | None:
        sql = text(f"SELECT {COLUMNS} FROM backup_log WHERE status = 'ok' ORDER BY backup_id DESC LIMIT 1")
        return self.session.execute(sql).first()

    def list_page(self, limit: int, offset: int) -> list[Row]:
        sql = text(f"SELECT {COLUMNS} FROM backup_log ORDER BY backup_id DESC LIMIT :limit OFFSET :offset")
        return list(self.session.execute(sql, {"limit": limit, "offset": offset}).all())

    def count(self) -> int:
        return self.session.execute(text("SELECT count(*) FROM backup_log")).scalar_one()
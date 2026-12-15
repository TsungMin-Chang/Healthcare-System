"""Backups of the clinical database and the evidence file store (DM-009).

A backup is one .tar file in BACKUP_DIR (its own Docker volume, apart from the database and the
evidence store) holding:

* `database.dump`: `pg_dump --format=custom` of the application's schema (`public`) and the schemas
  of the extensions it uses (PostGIS, pgRouting, btree_gist; Supabase keeps them in `extensions`).
  Supabase's own schemas (auth, storage, ...) are left out: they belong to Supabase.
* `evidence/`: the evidence files exactly as stored, so they stay encrypted (DM-011).

Each finished backup appends one `backup_log` row (append-only, FR v4) with its start and end
time, size, SHA-256 and status. pg_dump reads every table, so it connects as the database owner:
BACKUP_POSTGRES_URI, or POSTGRES_URI when that is unset. One backup runs at a time (a PostgreSQL
advisory lock), so the daily job and POST /backups never overlap. Restore: scripts/restore_backup.py.
"""

import hashlib
import logging
import os
import secrets
import subprocess
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import Conflict
from app.repositories.postgres.backup_repository import BackupRepository
from app.schemas.common import Page, PageQuery
from app.schemas.enums import BackupStatus
from app.schemas.records import BackupRead, BackupStarted

log = logging.getLogger(__name__)

BACKUP_LOCK = 9009  # pg_advisory_lock key: one backup at a time
EXTENSIONS = ("postgis", "pgrouting", "btree_gist")
DUMP_TIMEOUT_SECONDS = 3600


def owner_dsn(settings: Settings) -> tuple[str, str | None]:
    """The owner's libpq URI without its password, and the password (given to pg_dump in PGPASSWORD,
    so it never appears on a command line). SY-003: sslmode=require unless the URI asks for more."""
    secret = settings.backup_postgres_uri or settings.postgres_uri
    url = make_url(secret.get_secret_value())
    url = url.set(drivername="postgresql", query={"sslmode": "require", **url.query})
    return url.set(password=None).render_as_string(hide_password=False), url.password


def libpq_env(password: str | None) -> dict[str, str]:
    env = {**os.environ, "PGCONNECT_TIMEOUT": "15"}
    if password:
        env["PGPASSWORD"] = password
    return env


class BackupService:
    """The API side: list the backups, and refuse to start one while another is running."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._backups = BackupRepository(session)

    def list(self, page: PageQuery) -> Page[BackupRead]:
        rows = self._backups.list_page(page.limit, page.offset)
        return Page[BackupRead](
            items=[BackupRead.model_validate(row._mapping) for row in rows],
            total=self._backups.count(),
            limit=page.limit,
            offset=page.offset,
        )

    def ensure_idle(self) -> BackupStarted:
        """409 while a backup holds the lock; otherwise the answer to POST /backups (the backup itself runs
        after the response, in run_backup)."""
        lock = {"key": BACKUP_LOCK}
        if not self._session.execute(text("SELECT pg_try_advisory_lock(:key)"), lock).scalar_one():
            raise Conflict("backup_running", "A backup is already running. Check GET /backups when it has finished.")
        self._session.execute(text("SELECT pg_advisory_unlock(:key)"), lock)
        return BackupStarted(status=BackupStatus.running, requested_at=datetime.now(UTC))


def run_backup(engine: Engine, settings: Settings) -> BackupRead | None:
    """Make one backup and append its backup_log row. None when another backup holds the lock.

    The lock lives on its own connection for the whole run (an advisory lock belongs to a connection,
    and a Session hands its connection back to the pool at every commit)."""
    with engine.connect() as lock_connection:
        if not lock_connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": BACKUP_LOCK}).scalar_one():
            log.warning("backup: skipped, another backup is running")
            return None
        lock_connection.commit()
        try:
            with Session(engine) as session:
                schemas, extensions = dump_scope(session)
                session.rollback()
                started = datetime.now(UTC)
                stamp = started.astimezone(settings.tz).strftime("%Y%m%d_%H%M%S")
                target = settings.backup_dir / f"backup_{stamp}_{secrets.token_hex(2)}.tar"  # never an earlier file
                try:
                    size_bytes, checksum = write_backup(settings, target, schemas, extensions)
                    status = BackupStatus.ok
                except Exception:
                    log.exception("backup to %s failed", target)
                    target.unlink(missing_ok=True)
                    size_bytes, checksum, status = None, None, BackupStatus.failed
                row = BackupRepository(session).record(
                    started, datetime.now(UTC), target.as_uri(), status.value, size_bytes, checksum
                )
                session.commit()
        finally:
            try:
                lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": BACKUP_LOCK})
                lock_connection.commit()
            except DBAPIError:  # the connection dropped during the dump: PostgreSQL released the lock with it
                log.warning("backup: the lock connection was lost before unlocking")
    result = BackupRead.model_validate(row._mapping)
    log.info("backup %s %s: %s (%s bytes)", result.backup_id, result.status, result.target_uri, result.size_bytes)
    return result


def dump_scope(session: Session) -> tuple[list[str], list[str]]:
    """What to dump: `public` plus the schemas the extensions live in (Supabase: `extensions`), and the
    extensions that are installed."""
    rows = session.execute(
        text(
            "SELECT e.extname, n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace"
            " WHERE e.extname = ANY (:names) ORDER BY 1"
        ),
        {"names": list(EXTENSIONS)},
    ).all()
    schemas = ["public", *sorted({row.nspname for row in rows} - {"public"})]
    return schemas, [row.extname for row in rows]


def write_backup(settings: Settings, target: Path, schemas: list[str], extensions: list[str]) -> tuple[int, str]:
    """database.dump (pg_dump custom format) and evidence/ in one .tar. Returns (size, sha256)."""
    dsn, password = owner_dsn(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        dump = Path(tmp) / "database.dump"
        command = ["pg_dump", "--format=custom", "--file", str(dump)]
        command += [f"--schema={schema}" for schema in schemas]
        command += [f"--extension={name}" for name in extensions]
        command += ["--dbname", dsn]
        result = subprocess.run(
            command, env=libpq_env(password), capture_output=True, text=True, timeout=DUMP_TIMEOUT_SECONDS
        )
        if result.returncode != 0:
            raise RuntimeError(f"pg_dump failed: {result.stderr.strip()}")
        partial = target.with_suffix(".part")
        try:
            with tarfile.open(partial, "w") as tar:
                tar.add(dump, arcname="database.dump")
                if settings.evidence_dir.is_dir():
                    tar.add(settings.evidence_dir, arcname="evidence")
            os.replace(partial, target)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
    digest = hashlib.sha256()
    with target.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return target.stat().st_size, digest.hexdigest()

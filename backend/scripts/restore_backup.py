"""Restore a backup made by DM-009 into a fresh database and copy the evidence files back.

    docker compose exec backend python scripts/restore_backup.py --target-uri URI               # newest 'ok' backup
    docker compose exec backend python scripts/restore_backup.py --target-uri URI --backup-id 3
    docker compose exec backend python scripts/restore_backup.py --target-uri URI \\
        --archive /data/backups/backup_20261215_020000.tar --checksum <sha256>                  # without backup_log

--target-uri names the database to create (postgresql://user:password@host:5432/healthcare_restore):
it must not exist yet, the user needs the CREATEDB right on that server, and the server must run
PostgreSQL 17 or newer with PostGIS and pgRouting (a dump loads only into its own version or a newer
one). The script never touches the live database and refuses a target that is the database of
POSTGRES_URI.

Steps: find the backup in backup_log (or take --archive when the live database is gone) and check
the file's SHA-256; create the database; load the dump with pg_restore (objects owned by the
target's user, no grants: run db/init/30_app_role.sql afterwards if the API connects as the
restricted role); put the extensions' schemas on its search path; copy into --evidence-dir
(default EVIDENCE_DIR) every evidence file missing there, never overwriting one; count the rows of
a few tables. To switch over, point POSTGRES_URI at the restored database.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import URL, create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.repositories.postgres.backup_repository import BackupRepository  # noqa: E402

CHECK_TABLES = ("patient", "appointment", "diagnosis", "evidence_file", "access_log", "backup_log")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def same_database(a: URL, b: URL) -> bool:
    return (a.host, a.port or 5432, a.database) == (b.host, b.port or 5432, b.database)


def find_archive(args: argparse.Namespace) -> tuple[Path, str | None]:
    if args.archive:
        return Path(args.archive), args.checksum
    settings = get_settings()
    engine = create_db_engine(settings)
    try:
        with Session(engine) as session:
            repo = BackupRepository(session)
            row = repo.get(args.backup_id) if args.backup_id else repo.latest_ok()
    finally:
        engine.dispose()
    if row is None or row.status != "ok":
        sys.exit("No finished ('ok') backup with that id in backup_log.")
    print(f"backup {row.backup_id} of {row.started_at:%Y-%m-%d %H:%M}")
    return Path(unquote(urlparse(row.target_uri).path)), row.checksum


def create_database(target: URL) -> None:
    """CREATE DATABASE on the target's server, through its maintenance database `postgres`."""
    maintenance = target.set(drivername="postgresql+psycopg", database="postgres")
    engine = create_engine(maintenance, isolation_level="AUTOCOMMIT")
    name = '"' + target.database.replace('"', '""') + '"'
    try:
        with engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}
            ).first()
            if exists:
                sys.exit(f"Database {target.database!r} already exists: choose a new name in --target-uri.")
            connection.exec_driver_sql(f"CREATE DATABASE {name} TEMPLATE template0 ENCODING 'UTF8'")
    finally:
        engine.dispose()


def set_search_path(target: URL) -> str:
    """Put the extensions' schemas on the new database's search path. Supabase keeps PostGIS and
    pgRouting in `extensions` and lists it in a database setting, which pg_dump does not carry."""
    engine = create_engine(target.set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            schemas = connection.execute(
                text(
                    "SELECT DISTINCT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace"
                    " WHERE n.nspname NOT IN ('public', 'pg_catalog') ORDER BY 1"
                )
            ).scalars().all()
            path = ", ".join(['"$user"', "public", *('"' + s.replace('"', '""') + '"' for s in schemas)])
            name = '"' + target.database.replace('"', '""') + '"'
            connection.exec_driver_sql(f"ALTER DATABASE {name} SET search_path = {path}")
    finally:
        engine.dispose()
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target-uri", required=True, help="database to create and load (postgresql://...)")
    parser.add_argument("--backup-id", type=int, help="backup_log.backup_id (default: the newest 'ok' backup)")
    parser.add_argument("--archive", help="a backup .tar file, when backup_log cannot be read")
    parser.add_argument("--checksum", help="the archive's SHA-256 from backup_log (with --archive)")
    parser.add_argument("--evidence-dir", type=Path, help="where to copy the evidence files (default EVIDENCE_DIR)")
    args = parser.parse_args()

    settings = get_settings()
    target = make_url(args.target_uri)
    target = target.set(query={"sslmode": "require", **target.query})
    if not target.database:
        sys.exit("--target-uri must name the database to create.")
    live = [settings.postgres_uri] + ([settings.backup_postgres_uri] if settings.backup_postgres_uri else [])
    if any(same_database(target, make_url(uri.get_secret_value())) for uri in live):
        sys.exit("Refusing to restore into the live database (POSTGRES_URI): name a new database in --target-uri.")

    # 1. the backup file, checked against its recorded SHA-256
    archive, checksum = find_archive(args)
    if not archive.is_file():
        sys.exit(f"Backup file not found: {archive}")
    if checksum is None:
        print("warning: no checksum given, the file is not checked")
    elif sha256_of(archive) != checksum:
        sys.exit(f"Checksum mismatch: {archive} changed after the backup.")
    else:
        print(f"{archive}: checksum ok")

    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")

        # 2. a fresh database, loaded from the dump
        create_database(target)
        dsn = target.set(drivername="postgresql", password=None).render_as_string(hide_password=False)
        env = {**os.environ, "PGCONNECT_TIMEOUT": "15"}
        if target.password:
            env["PGPASSWORD"] = target.password
        # --clean --if-exists: the dump creates the public schema itself, so the new database's empty one
        # goes first. Safe here: the database was created a moment ago.
        result = subprocess.run(
            [
                "pg_restore", "--no-owner", "--no-privileges", "--no-publications", "--no-subscriptions",
                "--clean", "--if-exists", "--exit-on-error", "--single-transaction",
                "--dbname", dsn, str(Path(tmp) / "database.dump"),
            ],
            env=env,
        )
        if result.returncode != 0:
            sys.exit(f"pg_restore failed (exit {result.returncode}); database {target.database!r} was created but is empty.")
        print(f"database {target.database!r} restored; search_path = {set_search_path(target)}")

        # 3. the evidence files that are missing (still encrypted: the same EVIDENCE_ENCRYPTION_KEY opens them)
        evidence_dir = args.evidence_dir or settings.evidence_dir
        restored = skipped = 0
        source = Path(tmp) / "evidence"
        for file in sorted(source.rglob("*")) if source.is_dir() else []:
            if not file.is_file():
                continue
            destination = evidence_dir / file.relative_to(source)
            if destination.exists():
                skipped += 1
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, destination)
            restored += 1
        print(f"evidence files copied back to {evidence_dir}: {restored} (already there: {skipped})")

    # 4. a quick look at the restored database
    check = create_engine(target.set(drivername="postgresql+psycopg"))
    try:
        with check.connect() as connection:
            for table in CHECK_TABLES:
                count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
                print(f"  {table}: {count} rows")
    finally:
        check.dispose()


if __name__ == "__main__":
    main()

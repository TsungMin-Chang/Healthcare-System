"""Application settings, read from environment variables (see `.env.example`).

Docker Compose passes the variables to the containers. When running outside Docker,
the repository-root `.env` (or `backend/.env`) is also read.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # --- application
    app_name: str = "ADB Mobile Healthcare API"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "production"] = "development"
    # Time zone used to interpret date-only and TIME values (e.g. "visits on 2026-12-01",
    # patrol_schedule.start_time). Stored timestamps are always TIMESTAMPTZ (SY-004).
    app_timezone: str = "Asia/Taipei"
    api_prefix: str = "/api"

    # --- PostgreSQL (system of record): the online database, e.g. Supabase's session pooler
    # postgresql://postgres.<project-ref>:<password>@<host>:5432/postgres. SY-003: encrypted
    # (sslmode=require) unless the URI asks for more, e.g. ?sslmode=verify-full&sslrootcert=<CA file>.
    postgres_uri: SecretStr

    # --- Neo4j (read-only projection; written only by the outbox sync worker), e.g. Neo4j Aura.
    # SY-003: the URI's scheme sets TLS; neo4j+s:// checks the certificate against the system's
    # trusted authorities.
    neo4j_uri: str
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr
    # Unset = the server's home database (Neo4j Aura names it after the instance).
    neo4j_database: str | None = None
    neo4j_query_api_url: str | None = None

    # --- auth (SY-002)
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, ge=1)
    # Failed logins for one username within the window before further attempts are refused (429).
    login_max_failures: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)

    # --- evidence file store and backups (RD-003, DM-009, DM-011)
    evidence_dir: Path = Path("/data/evidence")
    backup_dir: Path = Path("/data/backups")
    # DM-009: pg_dump reads every table, so it needs the database owner. Unset = POSTGRES_URI (online
    # that is Supabase's `postgres`); set it when the API connects as the restricted role (RD-009).
    backup_postgres_uri: SecretStr | None = None
    evidence_max_bytes: int = 500 * 1024 * 1024
    # DM-011: AES-256 key (64 hex characters) for evidence files at rest, and the id stored
    # with each file (`evidence_file.encryption_key_id`) so the key can be rotated later.
    evidence_encryption_key: SecretStr | None = None
    evidence_key_id: str = "k1"

    # --- emergencies (RT-005): patients phone this number; the administrator enters the alert
    emergency_phone: str = "03-5326151"

    # --- real-time notifications (RT-011): tell the patient when the ETA moves by at least this much
    eta_change_notify_minutes: int = Field(default=15, ge=1)

    # --- email (RT-008): a patient whose doctor becomes unavailable also gets an email.
    # Emails are queued in `email_outbox` with the notification; `python -m app.workers email` sends them.
    # SMTP_HOST empty: emails stay queued (nothing is sent).
    smtp_host: str | None = None
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    email_from: str = "Mobile Healthcare <no-reply@healthcare.example>"
    app_public_url: str = "http://localhost:3000"   # the link in the email (the patient app)
    email_poll_seconds: float = 5.0
    email_batch_size: int = 20

    # --- connectivity
    # Aura from Taiwan often needs >3 s
    db_connect_timeout_seconds: int = Field(default=15, ge=1)

    # --- workers
    outbox_poll_seconds: float = 2.0
    outbox_batch_size: int = 100
    # TDX (RT-001) runs on demand (see app/workers/jobs/tdx_fetch.py), to stay inside the free quota
    tdx_fetch_interval_minutes: int = Field(default=15, ge=5)
    tdx_max_refreshes_per_day: int = Field(default=40, ge=0)
    tdx_failure_backoff_minutes: int = Field(default=60, ge=1)
    tdx_scheduled: bool = False      # true: also fetch on a timer (old behaviour; uses the quota all day)
    tdx_client_id: str | None = None
    tdx_client_secret: SecretStr | None = None
    backup_hour: int = Field(default=2, ge=0, le=23)

    @field_validator("neo4j_database", "neo4j_query_api_url", "backup_postgres_uri", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        """Docker Compose passes unset variables as empty strings."""
        return None if value == "" else value

    @field_validator("app_timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        ZoneInfo(value)  # raises if the name is unknown
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)

    @property
    def postgres_url(self) -> URL:
        url = make_url(self.postgres_uri.get_secret_value()).set(drivername="postgresql+psycopg")
        return url.set(query={"sslmode": "require", **url.query})  # SY-003: encrypted by default


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment

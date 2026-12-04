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
from sqlalchemy.engine import URL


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

    # --- PostgreSQL (system of record)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "healthcare"
    postgres_user: str = "healthcare"
    postgres_password: SecretStr
    # SY-003: Docker Compose sets "verify-full" with TLS_CA_FILE; PostgreSQL there rejects
    # unencrypted TCP connections (db/postgres/pg_hba.conf).
    postgres_sslmode: Literal["disable", "allow", "prefer", "require", "verify-ca", "verify-full"] = "prefer"

    # --- Neo4j (read-only projection; written only by the outbox sync worker)
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr
    neo4j_database: str = "neo4j"
    # SY-003: Bolt over TLS (Docker Compose: true; the Neo4j server there refuses plain Bolt).
    neo4j_encrypted: bool = False

    # --- TLS (SY-003): the certificate authority that signed the database and API certificates
    # (created by scripts/dev_certs.py). Unset = the system's trusted authorities.
    tls_ca_file: Path | None = None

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
    evidence_max_bytes: int = 500 * 1024 * 1024
    # DM-011: AES-256 key (64 hex characters) for evidence files at rest, and the id stored
    # with each file (`evidence_file.encryption_key_id`) so the key can be rotated later.
    evidence_encryption_key: SecretStr | None = None
    evidence_key_id: str = "k1"

    # --- connectivity
    db_connect_timeout_seconds: int = Field(default=3, ge=1)

    # --- workers
    outbox_poll_seconds: float = 2.0
    outbox_batch_size: int = 100
    tdx_fetch_interval_minutes: int = 5
    tdx_client_id: str | None = None
    tdx_client_secret: SecretStr | None = None
    backup_hour: int = Field(default=2, ge=0, le=23)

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
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
            query={"sslmode": self.postgres_sslmode}
            | ({"sslrootcert": str(self.tls_ca_file)} if self.tls_ca_file else {}),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment

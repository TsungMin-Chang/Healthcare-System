"""PostgreSQL probe for GET /health (SY-004)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, text

from app.core.timeutils import utc_now

_PROBE_SQL = text(
    """
    SELECT clock_timestamp()                   AS db_time,
           current_setting('TimeZone')         AS tz,
           current_setting('server_version')   AS version,
           (SELECT coalesce(jsonb_object_agg(extname, extversion), '{}'::jsonb)
              FROM pg_extension
             WHERE extname IN ('postgis', 'pgrouting', 'btree_gist')) AS extensions
    """
)


@dataclass(frozen=True)
class PostgresProbe:
    time: datetime
    timezone: str
    version: str
    extensions: dict[str, str]
    sent_at: datetime
    received_at: datetime


class PostgresHealthRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def probe(self) -> PostgresProbe:
        with self._engine.connect() as conn:  # connect first so the timed round trip excludes it
            sent_at = utc_now()
            row = conn.execute(_PROBE_SQL).one()
            received_at = utc_now()
        return PostgresProbe(
            time=row.db_time,
            timezone=row.tz,
            version=f"PostgreSQL {row.version}",
            extensions=dict(row.extensions),
            sent_at=sent_at,
            received_at=received_at,
        )

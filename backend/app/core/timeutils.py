"""Time-zone-aware datetime helpers (SY-004).

Rules:
* Every timestamp the API accepts or returns is ISO 8601 with an offset
  (Pydantic `AwareDatetime` rejects naive values).
* Event times (logs, `given_at`, `reported_at`, ...) come from the database clock
  (`now()` defaults), never from the client.
* Date-only and TIME values (e.g. "appointments on 2026-12-01", patrol schedule
  start/end) are interpreted in `Settings.app_timezone`.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def utc_now() -> datetime:
    return datetime.now(UTC)


def now_in(tz: ZoneInfo) -> datetime:
    return datetime.now(tz)


def ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a time zone offset")
    return value


def local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[start, end) of a calendar day in the given time zone, as aware datetimes."""
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start, start + timedelta(days=1)


def postgres_day_of_week(value: datetime) -> int:
    """0 = Sunday ... 6 = Saturday, matching PostgreSQL EXTRACT(DOW) and the schema CHECKs."""
    return (value.isoweekday()) % 7

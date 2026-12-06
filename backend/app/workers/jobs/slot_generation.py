"""Generate the next 14 local calendar days of doctor slots (GFR-001)."""

import logging

from sqlalchemy import Connection, text

from app.core.config import Settings
from app.core.database import create_db_engine

log = logging.getLogger(__name__)
SLOT_MINUTES = 30
HORIZON_DAYS = 14


def generate_slots(connection: Connection, timezone: str) -> int:
    return connection.execute(text("""
        WITH local_days AS (
            SELECT (now() AT TIME ZONE :timezone)::date + day_offset AS day
            FROM generate_series(0, :last_day) AS days(day_offset)
        ),
        candidates AS (
            SELECT DISTINCT ON (availability.doctor_id, local_start)
                   availability.doctor_id, local_start, availability.slot_type
            FROM local_days
            JOIN doctor_availability AS availability
              ON availability.day_of_week = EXTRACT(DOW FROM local_days.day)
            CROSS JOIN LATERAL generate_series(
                local_days.day + availability.start_time,
                local_days.day + availability.end_time - make_interval(mins => :minutes),
                make_interval(mins => :minutes)
            ) AS slots(local_start)
            ORDER BY availability.doctor_id, local_start,
                     (availability.slot_type = 'emergency') DESC, availability.availability_id
        ),
        inserted AS (
            INSERT INTO doctor_slot (doctor_id, starts_at, ends_at, slot_type)
            SELECT doctor_id, local_start AT TIME ZONE :timezone,
                   (local_start + make_interval(mins => :minutes)) AT TIME ZONE :timezone, slot_type
            FROM candidates
            WHERE local_start AT TIME ZONE :timezone >= now()
              AND (local_start + make_interval(mins => :minutes)) AT TIME ZONE :timezone
                  > local_start AT TIME ZONE :timezone
            ORDER BY doctor_id, local_start
            ON CONFLICT (doctor_id, starts_at) DO NOTHING
            RETURNING slot_id
        )
        SELECT count(*) FROM inserted
    """), {"timezone": timezone, "last_day": HORIZON_DAYS - 1, "minutes": SLOT_MINUTES}).scalar_one()


def run(settings: Settings) -> None:
    engine = create_db_engine(settings)
    try:
        with engine.begin() as connection:
            count = generate_slots(connection, settings.tz.key)
        log.info("slot_generation: inserted %d slots", count)
    finally:
        engine.dispose()

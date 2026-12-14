"""Does this database have `appointment.video_link` (PAT-002, GFR-011)?

The schema has it; a v2 database gets it from `db/migrations/v2_video_link_evidence_retention.sql`.
Until that migration is applied, remote appointments are booked without a call link. The answer is
read once per process from `information_schema` and kept.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

_has_video_link: bool | None = None


def has_video_link(session: Session) -> bool:
    global _has_video_link
    if _has_video_link is None:
        _has_video_link = bool(
            session.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'appointment' AND column_name = 'video_link')"
                )
            ).scalar_one()
        )
    return _has_video_link

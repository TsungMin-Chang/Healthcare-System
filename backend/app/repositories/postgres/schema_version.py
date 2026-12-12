"""Which schema this database has: v2 (original) or v3 (six services).

The same backend code runs on both branches. Where the two schemas differ, code asks here:

| v2 | v3 |
|----|----|
| home visit = modality `Offline` | home visit = modality `HomeVisit` (and `Hospital` exists) |
| `route_stop.alert_id` | `route_stop.stop_type` + `route_stop.trip_id` |

The answer is read once per process from `information_schema` and kept.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

_is_v3: bool | None = None
_has_video_link: bool | None = None


def is_v3(session: Session) -> bool:
    global _is_v3
    if _is_v3 is None:
        _is_v3 = bool(
            session.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'route_stop' AND column_name = 'stop_type')"
                )
            ).scalar_one()
        )
    return _is_v3


def home_visit_modality(session: Session) -> str:
    """The `modality` value of a home visit by a patrol car."""
    return "HomeVisit" if is_v3(session) else "Offline"


def has_video_link(session: Session) -> bool:
    """Does `appointment.video_link` exist? (v3 schema, or v2 after `v2_video_link_evidence_retention.sql`)"""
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

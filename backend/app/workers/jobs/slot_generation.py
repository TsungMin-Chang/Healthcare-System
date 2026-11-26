"""Generate `doctor_slot` rows for the next 14 days from `doctor_availability`. (GFR-001)

`generate_series` in fixed steps (slot length is a team decision); skip existing (doctor_id, starts_at).
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("slot_generation: not implemented yet (GFR-001)")

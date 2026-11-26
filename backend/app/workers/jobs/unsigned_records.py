"""Flag diagnoses left unsigned for more than 24 hours. (DM-005)

Notify the doctor and administrator; institutional signatures still count as 'to replace'.
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("unsigned_records: not implemented yet (DM-005)")

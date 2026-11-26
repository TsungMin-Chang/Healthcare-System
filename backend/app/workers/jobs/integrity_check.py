"""Re-hash every stored evidence file and flag mismatches. (DM-010)

Update `evidence_file.integrity_status` and `last_verified_at`; missing files become `missing`.
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("integrity_check: not implemented yet (DM-010)")

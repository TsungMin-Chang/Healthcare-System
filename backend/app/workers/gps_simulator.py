"""GPS simulator (RT-013): every GPS_SIMULATOR_SECONDS, move each car along its active route.

Run: `python -m app.workers gps` (compose service `gps-simulator`, profile `workers`).
The positions follow the route ETAs, so the live map shows the cars where the plan says they are.
"""

import logging
import os
import time

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import create_db_engine
from app.services.fleet_service import FleetService

log = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    seconds = int(os.getenv("GPS_SIMULATOR_SECONDS", "15"))
    engine = create_db_engine(settings)
    log.info("gps simulator: one step every %s s", seconds)
    try:
        while True:
            try:
                with Session(engine) as session:
                    moved = FleetService(session, settings).simulate_step()
                log.info("gps simulator: moved %d cars", moved)
            except Exception:   # keep simulating after a database hiccup
                log.exception("gps simulator step failed")
            time.sleep(seconds)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()

"""Fetch live road speeds and incidents from TDX (or the simulated feed). (RT-001)

Map TDX road sections to pgRouting edges through `tdx_section_map`; upsert `live_edge_speed`.
Incidents become `traffic_event` rows with source `tdx` (or `simulated`).
Then check active routes for RT-003 re-routing (ETA +5 min or +20 %).
Needs TDX_CLIENT_ID / TDX_CLIENT_SECRET; without them use a simulated feed of the same shape.
"""

import logging

from app.core.config import Settings

log = logging.getLogger(__name__)


def run(settings: Settings) -> None:
    log.warning("tdx_fetch: not implemented yet (RT-001)")

"""Fetch live road speeds from Taiwan's TDX platform (RT-001), then re-route (RT-003).

On demand only, so the free TDX quota is not used up while nobody is looking (`request_refresh`):
the backend starts a refresh when the Live map asks for the feed status (`GET /api/traffic-feed/status`),
an admin plans a route (`POST /api/routes`), proposes cars for an emergency (`POST .../dispatches`) or
presses refresh (`POST /api/traffic-feed/refreshes`), and the last refresh is older than
TDX_FETCH_INTERVAL_MINUTES. At most TDX_MAX_REFRESHES_PER_DAY a day per process, and after a failed
call (wrong key, suspended key, rate limit) nothing for TDX_FAILURE_BACKOFF_MINUTES. The scheduled job
(`tdx_fetch.run` every interval) runs only when TDX_SCHEDULED=true.

A refresh:

1. Get a token with TDX_CLIENT_ID / TDX_CLIENT_SECRET (OAuth client credentials).
2. Detectors not matched yet: map each vehicle detector (VD) to the road segments within
   MATCH_METERS of it (`tdx_section_map`: detector id -> `ways.gid`). Matching points to the
   nearest road is cheap and needs no TDX section shapes. TDX has no city detector feed for
   Hsinchu City, so three feeds are read: the freeways (matched to motorway segments only), the
   provincial highways, and Hsinchu County. Detectors outside the road map match nothing.
3. Read the live detector data, average the lane speeds of each detector and save them on its
   road segments (`live_edge_speed`, source `tdx`). Routing uses speeds younger than 15 minutes
   instead of the map's speed limits (see RoutingRepository).
4. Check today's active routes and re-plan the ones that became slower (RT-003).

Without TDX credentials or without the road map the job does nothing: routing keeps the static
costs. Simplification: TDX incident news has no position, so incidents are not imported; blocked
roads are reported in the app (RT-002).
"""

import json
import logging
import threading
import time
from datetime import date
import urllib.error
import urllib.parse
import urllib.request

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import create_db_engine
from app.repositories.postgres.routing_repository import RoutingRepository
from app.repositories.postgres.traffic_repository import TrafficRepository

log = logging.getLogger(__name__)

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
API_URL = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic"
# (feed path, motorway segments only?)  Hsinchu City itself has no city VD feed on TDX.
FEEDS = (("Freeway", True), ("Highway", False), ("City/HsinchuCounty", False))
MATCH_METERS = 40
PAUSE_SECONDS = 3     # before each TDX request (rate limit); a refresh makes 3 requests, 6 the first time
RETRIES = 1           # after "429 Too Many Requests": wait 20 s once, then give up until the back-off ends
_token: dict = {"value": None, "expires": 0.0}
_tried: set[str] = set()   # detectors already matched (or found too far from any road) in this process


def has_tdx_key(settings: Settings) -> bool:
    return bool(settings.tdx_client_id and settings.tdx_client_secret and settings.tdx_client_secret.get_secret_value())


def _access_token(settings: Settings) -> str:
    if _token["value"] and _token["expires"] > time.time() + 60:
        return _token["value"]
    data = urllib.parse.urlencode({
        "grant_type": "client_credentials", "client_id": settings.tdx_client_id,
        "client_secret": settings.tdx_client_secret.get_secret_value(),
    }).encode()
    request = urllib.request.Request(TOKEN_URL, data=data,
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(request, timeout=20) as response:
        body = json.load(response)
    _token.update(value=body["access_token"], expires=time.time() + float(body.get("expires_in", 3600)))
    return _token["value"]


def _get(path: str, token: str) -> list[dict]:
    """GET a TDX list. The answer is a list, or an object holding the list (e.g. {"VDLives": [...]}).
    TDX limits requests per key: wait PAUSE_SECONDS before each request, and after "429 Too Many
    Requests" wait longer and try again (RETRIES times)."""
    request = urllib.request.Request(f"{API_URL}/{path}?%24format=JSON",
                                     headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    for attempt in range(RETRIES + 1):
        time.sleep(PAUSE_SECONDS if attempt == 0 else 20 * attempt)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.load(response)
            break
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == RETRIES:
                raise
            log.info("tdx_fetch: rate limit on %s, waiting before try %d", path, attempt + 2)
    if isinstance(body, list):
        return body
    return next((value for value in body.values() if isinstance(value, list)), [])


def lane_speed(live: dict) -> float | None:
    """Average speed (km/h) of a detector's lanes with a plausible reading."""
    speeds = [float(lane["Speed"]) for flow in live.get("LinkFlows") or [] for lane in flow.get("Lanes") or []
              if isinstance(lane.get("Speed"), int | float) and 0 < lane["Speed"] < 150]
    return sum(speeds) / len(speeds) if speeds else None


def fetch(settings: Settings, session: Session) -> dict:
    """One refresh; returns counts for the log. Commits."""
    routing, traffic = RoutingRepository(session), TrafficRepository(session)
    if not has_tdx_key(settings):
        return {"skipped": "no TDX_CLIENT_ID / TDX_CLIENT_SECRET (static road costs are used)"}
    if not routing.has_road_network():
        return {"skipped": "the road network is not loaded"}
    token = _access_token(settings)

    lives: list[dict] = []
    mapping = traffic.section_map()
    for feed, motorway in FEEDS:
        feed_lives = _get(f"Live/VD/{feed}", token)
        log.info("tdx_fetch: %s: %d detector readings", feed, len(feed_lives))
        lives += feed_lives
        unmapped = {live.get("VDID") for live in feed_lives} - set(mapping) - _tried - {None}
        if not unmapped:
            continue
        # new detectors: match them to the nearest road segments, once per process, in one query
        detectors = [(vd["VDID"], vd["PositionLon"], vd["PositionLat"]) for vd in _get(f"VD/{feed}", token)
                     if vd.get("VDID") in unmapped and isinstance(vd.get("PositionLon"), int | float)
                     and isinstance(vd.get("PositionLat"), int | float)]
        pairs = routing.match_detectors(detectors, MATCH_METERS, motorway)
        log.info("tdx_fetch: %s: %d new detectors, %d matched to the road map", feed, len(detectors),
                 len({d for d, _ in pairs}))
        traffic.save_section_map(pairs)
        session.commit()
        _tried.update(unmapped)
        mapping = traffic.section_map()

    speeds: dict[int, float] = {}
    for live in lives:
        speed = lane_speed(live)
        for gid in mapping.get(live.get("VDID"), []) if speed else []:
            speeds[gid] = speed
    now = session.execute(text("SELECT now()")).scalar_one()
    saved = traffic.save_speeds(speeds, now)
    session.commit()
    return {"detectors_mapped": len([k for k in mapping if k in {live.get("VDID") for live in lives}]),
            "detector_readings": len(lives), "road_segments_updated": saved}


def run(settings: Settings) -> bool:
    from app.services.traffic_service import (
        TrafficService,  # services import repositories; keep jobs light
    )

    engine = create_db_engine(settings)
    try:
        with Session(engine) as session:
            try:
                counts = fetch(settings, session)
            except OSError as error:   # network, HTTP or TDX errors (rate limit too): keep the old speeds, try next time
                session.rollback()
                log.warning("tdx_fetch: TDX not reachable: %s", error)
                return False
            log.info("tdx_fetch: %s", counts)
            if "skipped" not in counts:
                rerouted = TrafficService(session, settings).reroute_affected("tdx:refresh")
                log.info("tdx_fetch: re-planned routes %s", rerouted)
            return True
    finally:
        engine.dispose()


# ------------------------------------------------------------------ on demand (saves the TDX quota)
_guard = threading.Lock()
_state: dict = {"running": False, "last_attempt": 0.0, "last_failure": 0.0, "day": None, "count": 0}


def request_refresh(settings: Settings, reason: str) -> str:
    """Start one refresh in the background if it is due; returns what happened.

    'started' | 'no_key' | 'running' | 'fresh' (refreshed less than TDX_FETCH_INTERVAL_MINUTES ago) |
    'backing_off' (the last call failed less than TDX_FAILURE_BACKOFF_MINUTES ago) | 'daily_limit'."""
    if not has_tdx_key(settings):
        return "no_key"
    now = time.time()
    with _guard:
        if _state["day"] != date.today():
            _state.update(day=date.today(), count=0)
        if _state["running"]:
            return "running"
        if now - _state["last_failure"] < settings.tdx_failure_backoff_minutes * 60:
            return "backing_off"
        if now - _state["last_attempt"] < settings.tdx_fetch_interval_minutes * 60:
            return "fresh"
        if _state["count"] >= settings.tdx_max_refreshes_per_day:
            return "daily_limit"
        _state.update(running=True, last_attempt=now, count=_state["count"] + 1)
    log.info("tdx_fetch: refresh %d today (%s)", _state["count"], reason)
    threading.Thread(target=_run_once, args=(settings,), daemon=True, name="tdx_fetch").start()
    return "started"


def _run_once(settings: Settings) -> None:
    ok = False
    try:
        ok = run(settings)
    except Exception:   # never let a background refresh kill the process
        log.exception("tdx_fetch: refresh failed")
    finally:
        with _guard:
            _state["running"] = False
            if not ok:
                _state["last_failure"] = time.time()

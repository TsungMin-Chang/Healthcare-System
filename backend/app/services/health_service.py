"""Health check (SY-004): server time vs. database time, and database reachability."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.core.config import Settings
from app.core.timeutils import now_in
from app.schemas.health import DatabaseHealth, HealthReport

log = logging.getLogger(__name__)


class _Probe(Protocol):
    time: datetime
    timezone: str
    version: str
    sent_at: datetime
    received_at: datetime


class _ProbeRepository(Protocol):
    def probe(self) -> _Probe: ...


class HealthService:
    def __init__(self, postgres: _ProbeRepository, graph: _ProbeRepository, settings: Settings) -> None:
        self._postgres = postgres
        self._graph = graph
        self._settings = settings

    def check(self) -> HealthReport:
        databases = {
            "postgres": self._measure("postgres", self._postgres.probe),
            "neo4j": self._measure("neo4j", self._graph.probe),
        }
        return HealthReport(
            status="ok" if all(db.status == "ok" for db in databases.values()) else "degraded",
            server_time=now_in(self._settings.tz),
            server_timezone=self._settings.app_timezone,
            version=self._settings.app_version,
            databases=databases,
        )

    @staticmethod
    def _measure(name: str, probe: Callable[[], _Probe]) -> DatabaseHealth:
        try:
            result = probe()
        except Exception as exc:  # any failure means "down"; report the class and message only
            log.warning("health: %s unreachable: %s", name, exc)
            return DatabaseHealth(status="down", error=f"{type(exc).__name__}: {exc}"[:300])
        round_trip = result.received_at - result.sent_at
        # The database read its clock roughly halfway through the round trip.
        midpoint = result.sent_at + round_trip / 2
        return DatabaseHealth(
            status="ok",
            time=result.time,
            timezone=result.timezone,
            clock_skew_ms=round((result.time - midpoint).total_seconds() * 1000, 3),
            latency_ms=round(round_trip.total_seconds() * 1000, 3),
            version=result.version,
            extensions=getattr(result, "extensions", None),
        )

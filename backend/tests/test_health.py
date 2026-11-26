"""GET /health reports server time and database time (SY-004).

The database probes are replaced with fakes so the test runs without PostgreSQL or Neo4j;
the real probes are exercised by the container healthcheck and `curl localhost:8000/health`.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api.health import get_health_service
from app.core.config import get_settings
from app.main import create_app
from app.services.health_service import HealthService

DB_CLOCK_AHEAD = timedelta(milliseconds=250)


@dataclass
class FakeProbe:
    time: datetime
    timezone: str
    version: str
    sent_at: datetime
    received_at: datetime
    extensions: dict[str, str] = field(default_factory=dict)


class FakeRepository:
    def __init__(self, timezone: str, version: str) -> None:
        self.timezone, self.version = timezone, version

    def probe(self) -> FakeProbe:
        sent = datetime.now(UTC)
        received = sent + timedelta(milliseconds=10)
        db_time = sent + timedelta(milliseconds=5) + DB_CLOCK_AHEAD
        return FakeProbe(db_time, self.timezone, self.version, sent, received, {"postgis": "3.5"})


def test_health_reports_server_and_database_time() -> None:
    app = create_app()
    fake_service = HealthService(
        FakeRepository("Asia/Taipei", "PostgreSQL 16"), FakeRepository("Asia/Taipei", "Neo4j 5"), get_settings()
    )
    app.dependency_overrides[get_health_service] = lambda: fake_service

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert datetime.fromisoformat(body["server_time"]).utcoffset() is not None  # ISO 8601 with offset
    for name in ("postgres", "neo4j"):
        db = body["databases"][name]
        assert db["status"] == "ok"
        assert datetime.fromisoformat(db["time"]).utcoffset() is not None
        assert abs(db["clock_skew_ms"] - DB_CLOCK_AHEAD.total_seconds() * 1000) < 1

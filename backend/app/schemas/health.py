"""GET /health (SY-004): server time vs. database time, and database reachability."""

from typing import Literal

from pydantic import AwareDatetime, Field

from app.schemas.common import ApiModel


class DatabaseHealth(ApiModel):
    status: Literal["ok", "down"]
    time: AwareDatetime | None = Field(default=None, description="The database's own clock.")
    timezone: str | None = Field(default=None, description="The database session time zone.")
    clock_skew_ms: float | None = Field(
        default=None, description="Database time minus server time (latency-corrected); SY-004 expects ~0."
    )
    latency_ms: float | None = None
    version: str | None = None
    extensions: dict[str, str] | None = Field(default=None, description="PostgreSQL extensions and versions.")
    error: str | None = None


class HealthReport(ApiModel):
    status: Literal["ok", "degraded"]
    server_time: AwareDatetime
    server_timezone: str
    version: str
    databases: dict[str, DatabaseHealth] = Field(description="Keys: `postgres`, `neo4j`.")

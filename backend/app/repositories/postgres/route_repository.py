"""PostgreSQL repository for `route`, `route_stop`.

Requirements: SD-003, SD-004, RT-003, RT-007

A new plan is a new `version` that supersedes the old one; only one active route per car and
day.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row

from app.repositories.postgres.base import PostgresRepository


class RouteRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    def get_with_stops(self, route_id: int) -> Row | None:
        raise NotImplementedError

    def insert_version(self, values: Mapping[str, Any], stops: list[Mapping[str, Any]]) -> Row:
        raise NotImplementedError

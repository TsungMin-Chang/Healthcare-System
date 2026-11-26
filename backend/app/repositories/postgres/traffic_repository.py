"""PostgreSQL repository for `traffic_event`.

Requirements: RT-001, RT-002, RT-004

Impacts: `ST_Intersects(traffic_event.geom, route.geom)` over active events and routes.
"""

from app.repositories.postgres.base import PostgresRepository


class TrafficRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # TODO: add the queries this aggregate needs (see the requirements above).

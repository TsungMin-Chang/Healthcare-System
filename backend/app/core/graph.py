"""Neo4j connection (official neo4j Python driver).

Neo4j is a read-only projection of PostgreSQL. API code must use `read_session()`:
Neo4j rejects write queries inside a READ-mode transaction, so a misplaced write fails
loudly. Only the outbox sync worker (`app.workers.outbox_sync`) opens write sessions.
"""

from typing import Any

from fastapi import Request
from neo4j import READ_ACCESS, Driver, GraphDatabase, Session, TrustCustomCAs, TrustSystemCAs

from app.core.config import Settings


def create_graph_driver(settings: Settings) -> Driver:
    tls: dict[str, Any] = {}
    if settings.neo4j_encrypted:  # SY-003: Bolt over TLS, server certificate checked against the CA
        trust = TrustCustomCAs(str(settings.tls_ca_file)) if settings.tls_ca_file else TrustSystemCAs()
        tls = {"encrypted": True, "trusted_certificates": trust}
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=settings.db_connect_timeout_seconds,
        connection_acquisition_timeout=settings.db_connect_timeout_seconds,
        max_connection_pool_size=20,
        **tls,
    )


def get_graph_driver(request: Request) -> Driver:
    return request.app.state.graph_driver


def read_session(driver: Driver, database: str) -> Session:
    """Session whose transactions are READ mode (API side)."""
    return driver.session(database=database, default_access_mode=READ_ACCESS)

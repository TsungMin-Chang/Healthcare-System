"""Neo4j connection (official neo4j Python driver).

Neo4j is a read-only projection of PostgreSQL. API code must use `read_session()`:
Neo4j rejects write queries inside a READ-mode transaction, so a misplaced write fails
loudly. Only the outbox sync worker (`app.workers.outbox_sync`) opens write sessions.
"""

from fastapi import Request
from neo4j import READ_ACCESS, Driver, GraphDatabase, Session

from app.core.config import Settings


def create_graph_driver(settings: Settings) -> Driver:
    # SY-003: TLS comes from the URI's scheme (neo4j+s:// for Neo4j Aura).
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=settings.db_connect_timeout_seconds,
        connection_acquisition_timeout=settings.db_connect_timeout_seconds,
        max_connection_pool_size=20,
    )


def get_graph_driver(request: Request) -> Driver:
    return request.app.state.graph_driver


def read_session(driver: Driver, database: str | None) -> Session:
    """Session whose transactions are READ mode (API side). `database` None = the server's home database."""
    return driver.session(database=database, default_access_mode=READ_ACCESS)

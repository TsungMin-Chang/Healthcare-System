"""Neo4j probe for GET /health (SY-004). Read-only, like every API-side graph repository."""

from dataclasses import dataclass
from datetime import datetime

from neo4j import Driver

from app.core.graph import read_session
from app.core.timeutils import utc_now


@dataclass(frozen=True)
class GraphProbe:
    time: datetime
    timezone: str
    version: str
    sent_at: datetime
    received_at: datetime


class GraphHealthRepository:
    def __init__(self, driver: Driver, database: str | None) -> None:
        self._driver = driver
        self._database = database

    def probe(self) -> GraphProbe:
        with read_session(self._driver, self._database) as session:
            # First query also opens the connection; the timed one below is a single round trip.
            component = session.run(
                # Neo4j Aura also lists a "Cypher" component; the kernel is the server version.
                "CALL dbms.components() YIELD name, versions, edition WHERE name = 'Neo4j Kernel' "
                "RETURN name, versions[0] AS version, edition"
            ).single(strict=True)
            sent_at = utc_now()
            record = session.run("RETURN datetime() AS now, datetime().timezone AS tz").single(strict=True)
            received_at = utc_now()
        return GraphProbe(
            time=record["now"].to_native(),
            timezone=record["tz"],
            version=f"{component['name']} {component['version']} {component['edition']}",
            sent_at=sent_at,
            received_at=received_at,
        )

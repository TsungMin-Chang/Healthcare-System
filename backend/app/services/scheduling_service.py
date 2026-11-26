"""Care requests, graph options and booking (PAT-002, GFR-007 ... GFR-011, ADM-001).

Reads options from Neo4j, books in PostgreSQL. Because the graph can lag behind
PostgreSQL, every option list carries `graph_may_be_stale` (GFR-005) and booking
re-checks conflicts in PostgreSQL (EXCLUDE constraints) before committing.
"""

from neo4j import Driver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.scheduling import AppointmentCreate, AppointmentRead, BookingOptionList


class SchedulingService:
    def __init__(self, session: Session, graph: Driver, settings: Settings) -> None:
        self._session = session
        self._graph = graph
        self._settings = settings

    def list_options(self, request_id: int, principal: Principal) -> BookingOptionList:
        """GFR-010 = GFR-007 doctors x GFR-008 cars, minus GFR-009 conflicts, ranked; stale flag from the outbox."""
        raise NotImplementedError

    def book(self, body: AppointmentCreate, principal: Principal) -> AppointmentRead:
        """GFR-011: one transaction; 23P01 exclusion_violation -> 409 booking_conflict."""
        raise NotImplementedError

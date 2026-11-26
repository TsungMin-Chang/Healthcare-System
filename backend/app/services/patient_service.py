"""Patient registration and locations (PAT-001, SD-001, DM-008)."""

from sqlalchemy.orm import Session

from app.core.security import Principal
from app.schemas.patients import PatientCreate, PatientLocationCreate, PatientLocationRead, PatientRead


class PatientService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def register(self, body: PatientCreate, principal: Principal) -> PatientRead:
        """One transaction: patient (hashed national ID), notice_ack, home location, optional login."""
        raise NotImplementedError

    def add_location(self, patient_id: int, body: PatientLocationCreate, principal: Principal) -> PatientLocationRead:
        """A new primary location closes the previous one (`valid_to = now()`)."""
        raise NotImplementedError

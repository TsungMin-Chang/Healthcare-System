"""Who may see whose clinical records (SY-002 row rules) and the log of denied attempts (RD-009).

* Patients: only their own records (RD-007).
* Doctors: patients they have a (non-cancelled) appointment with or have diagnosed.
* Other roles only where an endpoint says so (`also`), e.g. the custodian for evidence metadata.

A denied attempt on an existing record is written to `access_log` and committed before the
403 is raised, so the rollback of the failed request cannot remove it.
"""

from collections.abc import Iterable
from typing import NoReturn

from sqlalchemy.orm import Session

from app.core.audit import AuditContext
from app.core.errors import Forbidden
from app.repositories.postgres.access_log_repository import AccessLogRepository
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.schemas.enums import Role


class ClinicalAccess:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._appointments = AppointmentRepository(session)
        self._log = AccessLogRepository(session)

    def can_access_patient(self, ctx: AuditContext, patient_id: int, also: Iterable[Role] = ()) -> bool:
        principal = ctx.principal
        if principal.role in set(also):
            return True
        if principal.role == Role.patient:
            return principal.patient_id == patient_id
        if principal.role == Role.doctor:
            return principal.doctor_id is not None and self._appointments.doctor_has_patient(
                principal.doctor_id, patient_id
            )
        return False

    def deny(self, action: str, records: Iterable[tuple[int | None, int | None]], detail: str) -> NoReturn:
        """Log a denied attempt on each (diagnosis_id, evidence_id), commit, and raise 403."""
        for diagnosis_id, evidence_id in records:
            self._log.log_denied(action, diagnosis_id, evidence_id)
        self._session.commit()
        raise Forbidden(detail)

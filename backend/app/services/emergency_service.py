"""Emergency alerts (RT-005).

FR v3 rule (2026-12-08): a patient or guardian reports an emergency by phone, and the
administrator enters the alert with the caller's name and relationship (`source: phone`).
Doctors raise alerts themselves (`source: doctor`). Patients cannot raise alerts through the
API; their view shows the emergency phone number instead (`GET /api/emergency-contact`).

Who may see what (SY-002): admin every alert; a doctor the alerts they raised or for patients
they have appointments with; a patient their own alerts. Anything else is answered with 404.
"""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.repositories.postgres.alert_repository import AlertRepository
from app.repositories.postgres.location_repository import LocationRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.schemas.common import Page
from app.schemas.enums import AlertSource, AlertStatus, Role
from app.schemas.realtime import (
    EmergencyAlertCreate,
    EmergencyAlertFilter,
    EmergencyAlertRead,
    EmergencyAlertUpdate,
    EmergencyContactRead,
)
from app.schemas.spatial import LocationRead
from app.services.paging import to_page
from app.services.spatial_service import save_location

OPEN_STATUSES = {AlertStatus.open, AlertStatus.dispatched}


class EmergencyService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._alerts = AlertRepository(session)

    @staticmethod
    def _to_read(row) -> EmergencyAlertRead:
        return EmergencyAlertRead(
            alert_id=row.alert_id, patient_id=row.patient_id,
            location=LocationRead(location_id=row.location_id, address=row.address, location_type=row.location_type,
                                  geometry=row.geometry, updated_at=row.location_updated_at),
            urgency_level=row.urgency_level, description=row.description, raised_by=row.raised_by,
            reported_at=row.reported_at, status=row.status, source=row.source, caller_name=row.caller_name,
            caller_relationship=row.caller_relationship, appointment_id=row.appointment_id,
            assigned_doctor_id=row.assigned_doctor_id, doctor_assigned_at=row.doctor_assigned_at, updated_at=row.updated_at,
        )

    def contact(self) -> EmergencyContactRead:
        return EmergencyContactRead(
            phone=self._settings.emergency_phone,
            instructions="In an emergency, call this number. The dispatcher enters the alert and sends a patrol car with a doctor.",
        )

    def raise_alert(self, body: EmergencyAlertCreate, principal: Principal) -> EmergencyAlertRead:
        if principal.role == Role.doctor:
            if body.source == AlertSource.phone:
                raise ApiError(403, "phone_reports_by_admin", "Phone reports are entered by the administrator.")
            source = AlertSource.doctor
        elif principal.role == Role.admin:
            source = body.source or AlertSource.phone
        else:   # the route only lets doctors and the administrator in
            raise ApiError(403, "forbidden", "Patients report emergencies by phone.")
        if source == AlertSource.phone and (body.caller_name is None or body.caller_relationship is None):
            raise ApiError(422, "caller_required", "A phone report needs caller_name and caller_relationship.")
        if PatientRepository(self._session).get(body.patient_id) is None:
            raise NotFound("Patient", body.patient_id)

        locations = LocationRepository(self._session)
        with database_errors(self._session):
            if body.location is not None:
                location_id = save_location(locations, body.location).location_id
            else:
                if locations.get(body.location_id) is None:
                    raise NotFound("Location", body.location_id)
                location_id = body.location_id
            alert_id = self._alerts.create({
                "patient_id": body.patient_id, "location_id": location_id,
                "urgency_level": int(body.urgency_level), "description": body.description,
                "raised_by": principal.user_id, "source": source.value,
                "caller_name": body.caller_name if source == AlertSource.phone else None,
                "caller_relationship": body.caller_relationship.value
                if source == AlertSource.phone and body.caller_relationship else None,
            })
            self._session.commit()
        return self._to_read(self._alerts.get(alert_id))

    def _visible(self, alert_id: int, principal: Principal):
        row = self._alerts.get(alert_id)
        if row is None:
            raise NotFound("Emergency alert", alert_id)
        if principal.role == Role.admin:
            return row
        if principal.role == Role.patient and principal.patient_id == row.patient_id:
            return row
        if (principal.role == Role.doctor and principal.doctor_id is not None
                and self._alerts.doctor_may_see(alert_id, principal.user_id, principal.doctor_id)):
            return row
        raise NotFound("Emergency alert", alert_id)

    def get_alert(self, alert_id: int, principal: Principal) -> EmergencyAlertRead:
        return self._to_read(self._visible(alert_id, principal))

    def list_alerts(self, filters: EmergencyAlertFilter, principal: Principal) -> Page[EmergencyAlertRead]:
        doctor_scope = None
        if principal.role == Role.doctor:
            if principal.doctor_id is None:
                raise ApiError(403, "forbidden", "A linked doctor is required.")
            doctor_scope = (principal.user_id, principal.doctor_id)
        rows, total = self._alerts.search(
            filters.status.value if filters.status else None,
            int(filters.urgency_level) if filters.urgency_level else None,
            filters.limit, filters.offset, visible_to_doctor=doctor_scope,
        )
        return to_page(rows, total, filters, EmergencyAlertRead, self._to_read)

    def update_alert(self, alert_id: int, body: EmergencyAlertUpdate, principal: Principal) -> EmergencyAlertRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        with database_errors(self._session):
            row = self._alerts.get(alert_id, for_update=True)
            if row is None:
                raise NotFound("Emergency alert", alert_id)
            if not changes:
                return self._to_read(row)
            if AlertStatus(row.status) not in OPEN_STATUSES:
                raise Conflict("alert_closed", f"Alert {alert_id} is already {row.status}.")
            self._alerts.update(alert_id, changes)
            self._session.commit()
        return self._to_read(self._alerts.get(alert_id))

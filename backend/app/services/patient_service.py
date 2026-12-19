"""Patient registration and locations (PAT-001, SD-001, DM-008).

Who may see what (SY-002):
* admin: every patient;
* doctor: patients they have an appointment with (read only);
* patient: only themselves.
Anything a user may not see is answered with 404, so ids of other patients are not revealed.
"""

import hashlib
import hmac

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, NotFound
from app.core.security import Principal, hash_password
from app.repositories.postgres.location_repository import LocationRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.schemas.common import Page
from app.schemas.enums import Role
from app.schemas.patients import (
    PatientBase,
    PatientCreate,
    PatientFilter,
    PatientLocationCreate,
    PatientLocationRead,
    PatientLocationUpdate,
    PatientRead,
    PatientUpdate,
)
from app.schemas.spatial import LocationCreate, LocationRead
from app.services.paging import to_page
from app.services.spatial_service import save_location

PATIENT_FIELDS = {
    "full_name",
    "birth_date",
    "phone",
    "email",
    "emergency_contact_name",
    "emergency_contact_phone",
    "guardian_name",
    "guardian_phone",
}


def _patient_location(row) -> PatientLocationRead:
    """Flat repository row -> PatientLocationRead with a nested LocationRead."""
    return PatientLocationRead(
        patient_location_id=row.patient_location_id,
        patient_id=row.patient_id,
        label=row.label,
        is_primary=row.is_primary,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        location=LocationRead(
            location_id=row.location_id,
            address=row.address,
            location_type=row.location_type,
            geometry=row.geometry,
            updated_at=row.location_updated_at,
        ),
    )


class PatientService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._patients = PatientRepository(session)
        self._locations = LocationRepository(session)

    # ------------------------------------------------------------ helpers
    def _hash_national_id(self, national_id: str) -> str:
        """Keyed SHA-256 (HMAC) so the same ID always gives the same hash but cannot be looked up
        without the server key. The key is JWT_SECRET, so keep that value fixed once data exists."""
        key = self._settings.jwt_secret.get_secret_value().encode()
        return hmac.new(key, national_id.encode(), hashlib.sha256).hexdigest()

    def check_access(self, patient_id: int, principal: Principal) -> None:
        """Raise 404 unless this user may read the patient (used by other services too)."""
        self._check_access(patient_id, principal)

    def current_point(self, patient_id: int) -> tuple[float, float, int]:
        """(lon, lat, location_id) of the patient's current primary location; 404 if there is none."""
        row = self._patients.primary_location(patient_id)
        if row is None:
            raise NotFound("Primary location of patient", patient_id)
        lon, lat = row.geometry["coordinates"][:2]
        return lon, lat, row.location_id

    def _check_access(self, patient_id: int, principal: Principal, write: bool = False) -> None:
        """Raise 404 when this user may not see (or change) the patient."""
        if principal.role == Role.admin:
            return
        if principal.role == Role.patient and principal.patient_id == patient_id:
            return
        if (
            not write
            and principal.role == Role.doctor
            and principal.doctor_id is not None
            and self._patients.doctor_has_patient(principal.doctor_id, patient_id)
        ):
            return
        raise NotFound("Patient", patient_id)

    def _read(self, patient_id: int) -> PatientRead:
        row = self._patients.get(patient_id)
        if row is None:
            raise NotFound("Patient", patient_id)
        primary = self._patients.primary_location(patient_id)
        return PatientRead.model_validate(
            {**row._mapping, "primary_location": _patient_location(primary) if primary else None}
        )

    # ------------------------------------------------------------ patients
    def list_patients(self, filters: PatientFilter, principal: Principal) -> Page[PatientRead]:
        doctor_id = principal.doctor_id if principal.role == Role.doctor else None
        if principal.role == Role.doctor and doctor_id is None:
            return Page[PatientRead](items=[], total=0, limit=filters.limit, offset=filters.offset)
        rows, total = self._patients.search(filters.q, filters.limit, filters.offset, doctor_id)
        return to_page(rows, total, filters, PatientRead)

    def get(self, patient_id: int, principal: Principal) -> PatientRead:
        self._check_access(patient_id, principal)
        return self._read(patient_id)

    def register(self, body: PatientCreate, principal: Principal) -> PatientRead:
        """One transaction: patient (hashed national ID), notice_ack, home location, optional login."""
        with database_errors(self._session):
            patient_id = self.add_patient(body, body.privacy_notice_version, body.home_location, body.national_id)
            if body.account is not None:
                self._patients.create_login(
                    patient_id, body.account.username, hash_password(body.account.password.get_secret_value())
                )
            self._session.commit()
        return self._read(patient_id)

    def add_patient(
        self,
        body: PatientBase,
        notice_version: int,
        home_location: LocationCreate | None,
        national_id: str | None = None,
    ) -> int:
        """Insert the patient, its notice_ack (DM-008) and the optional home location (SD-001).

        Used by the administrator's registration and by the patient's own sign-up. Does not commit.
        """
        values = body.model_dump(include=PATIENT_FIELDS, mode="json")
        if national_id:
            values["national_id_hash"] = self._hash_national_id(national_id)
        patient_id = self._patients.create(values).patient_id
        self._patients.acknowledge_notice(patient_id, notice_version)
        if home_location is not None:
            location = save_location(self._locations, home_location)
            self._patients.add_location(patient_id, location.location_id, "home", is_primary=True)
        return patient_id

    def update(self, patient_id: int, body: PatientUpdate, principal: Principal) -> PatientRead:
        self._check_access(patient_id, principal, write=True)
        changes = body.model_dump(exclude_unset=True, mode="json")
        if changes:
            with database_errors(self._session):
                if self._patients.update(patient_id, changes) is None:
                    raise NotFound("Patient", patient_id)
                self._session.commit()
        return self._read(patient_id)

    # ------------------------------------------------------------ patient locations (SD-001)
    def list_locations(self, patient_id: int, principal: Principal) -> list[PatientLocationRead]:
        self._check_access(patient_id, principal)
        if self._patients.get(patient_id) is None:
            raise NotFound("Patient", patient_id)
        return [_patient_location(row) for row in self._patients.list_locations(patient_id)]

    def add_location(self, patient_id: int, body: PatientLocationCreate, principal: Principal) -> PatientLocationRead:
        """A new primary location ends the previous one (`valid_to` = the new one's `valid_from`)."""
        self._check_access(patient_id, principal, write=True)
        if self._patients.get(patient_id) is None:
            raise NotFound("Patient", patient_id)
        if (body.location_id is None) == (body.location is None):
            raise ApiError(422, "invalid_value", "Give exactly one of location_id or location.")
        with database_errors(self._session):
            if body.location is not None:
                location_id = save_location(self._locations, body.location).location_id
            else:
                if self._locations.get(body.location_id) is None:
                    raise NotFound("Location", body.location_id)
                location_id = body.location_id
            if body.is_primary:
                self._patients.end_primary_locations(patient_id, body.valid_from)
            row = self._patients.add_location(patient_id, location_id, body.label, body.is_primary, body.valid_from)
            self._session.commit()
        return _patient_location(row)

    def update_location(
        self, patient_id: int, patient_location_id: int, body: PatientLocationUpdate, principal: Principal
    ) -> PatientLocationRead:
        self._check_access(patient_id, principal, write=True)
        current = self._patients.get_location(patient_id, patient_location_id)
        if current is None:
            raise NotFound("Patient location", patient_location_id)
        changes = body.model_dump(exclude_unset=True)
        if changes.get("valid_to") is not None and changes["valid_to"] <= current.valid_from:
            raise ApiError(422, "invalid_value", "valid_to must be after valid_from.")
        with database_errors(self._session):
            if changes.get("is_primary"):
                self._patients.end_primary_locations(patient_id, None, except_id=patient_location_id)
            row = self._patients.update_location(patient_id, patient_location_id, changes) if changes else current
            self._session.commit()
        return _patient_location(row)

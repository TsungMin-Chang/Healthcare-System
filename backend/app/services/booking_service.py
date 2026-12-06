"""PostgreSQL side of scheduling: care requests (PAT-002), booking with conflict re-check
(GFR-011, GFR-009), appointments of a day with car, crew and doctor (ADM-001), doctor slots.

The graph side (doctor/car candidates and booking options from Neo4j, GFR-007 ... GFR-010)
stays in `scheduling_service.py`.

Who may see what (SY-002): admin everything; a patient their own requests and appointments;
a doctor their own appointments; crew the appointments of a car they have a shift on.
Anything not visible is answered with 404.
"""

import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import local_day_bounds
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.care_request_repository import CareRequestRepository
from app.repositories.postgres.crew_repository import CrewRepository
from app.repositories.postgres.doctor_repository import DoctorRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.repositories.postgres.patrol_car_repository import PatrolCarRepository
from app.repositories.postgres.schema_version import home_visit_modality, is_v3
from app.repositories.postgres.unavailability_repository import UnavailabilityRepository
from app.schemas.briefs import CrewBrief, DoctorBrief, PatrolCarBrief
from app.schemas.common import Page
from app.schemas.enums import AppointmentStatus, CareRequestStatus, Role
from app.schemas.scheduling import (
    AppointmentCreate,
    AppointmentFilter,
    AppointmentRead,
    AppointmentUpdate,
    CareRequestCreate,
    CareRequestFilter,
    CareRequestRead,
    CareRequestUpdate,
    SlotFilter,
    SlotRead,
)
from app.schemas.spatial import LocationRead
from app.services.paging import to_page

# The hospital system's video-call address for remote appointments (v3). Synthetic for the demo.
VIDEO_BASE = "https://video.hsinchu-hospital.example/room/"


class BookingService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._requests = CareRequestRepository(session)
        self._appointments = AppointmentRepository(session)
        self._crew = CrewRepository(session)
        self._doctors = DoctorRepository(session)
        self._patients = PatientRepository(session)
        self._unavailability = UnavailabilityRepository(session)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _own_patient(principal: Principal, patient_id: int) -> bool:
        return principal.role == Role.admin or (principal.role == Role.patient and principal.patient_id == patient_id)

    def _request_visible(self, request_id: int, principal: Principal):
        row = self._requests.get(request_id)
        if row is None or not self._own_patient(principal, row.patient_id):
            raise NotFound("Care request", request_id)
        return row

    def _appointment_visible(self, row, principal: Principal) -> bool:
        if principal.role == Role.admin:
            return True
        if principal.role == Role.patient:
            return principal.patient_id == row.patient_id
        if principal.role == Role.doctor:
            return principal.doctor_id == row.doctor_id
        if principal.role == Role.crew and row.patrol_car_id is not None and principal.crew_member_id:
            return self._crew.works_on_car(principal.crew_member_id, row.patrol_car_id, row.scheduled_start, row.scheduled_end)
        return False

    def _to_read(self, row) -> AppointmentRead:
        crew = self._crew.crew_on_shift(row.patrol_car_id, row.scheduled_start) if row.patrol_car_id else []
        return AppointmentRead(
            appointment_id=row.appointment_id,
            patient_id=row.patient_id,
            doctor=DoctorBrief(doctor_id=row.doctor_id, full_name=row.doctor_name, specialty_code=row.specialty_code),
            patrol_car=PatrolCarBrief(patrol_car_id=row.patrol_car_id, plate_number=row.plate_number, status=row.car_status)
            if row.patrol_car_id else None,
            crew=[CrewBrief.model_validate(c) for c in crew],
            location=LocationRead(location_id=row.location_id, address=row.address, location_type=row.location_type,
                                  geometry=row.geometry, updated_at=row.location_updated_at),
            slot_id=row.slot_id,
            care_request_id=row.care_request_id,
            modality=row.modality,
            scheduled_start=row.scheduled_start,
            scheduled_end=row.scheduled_end,
            video_link=row.video_link,
            triage_level=row.triage_level,
            status=row.status,
            updated_at=row.updated_at,
        )

    # ------------------------------------------------------------ care requests (PAT-002)
    def create_care_request(self, body: CareRequestCreate, principal: Principal) -> CareRequestRead:
        if not self._own_patient(principal, body.patient_id) or self._patients.get(body.patient_id) is None:
            raise NotFound("Patient", body.patient_id)
        modality = body.modality.value
        location_id = body.location_id
        if location_id is None:
            if modality == "Hospital":   # v3: hospital appointments take place at the one hospital
                location_id = self._session.execute(text("SELECT min(location_id) FROM clinic")).scalar_one()
            else:                        # home visits and remote diagnosis: the patient's home
                home = self._patients.primary_location(body.patient_id)
                if home is None:
                    raise ApiError(422, "no_home_location", "The patient has no current home location; give location_id.")
                location_id = home.location_id
        values = body.model_dump(mode="json", exclude={"location_id"})
        values.update(location_id=location_id, submitted_by=principal.user_id)
        with database_errors(self._session):
            row = self._requests.create(values)
            self._session.commit()
        return CareRequestRead.model_validate(row)

    def list_care_requests(self, filters: CareRequestFilter, principal: Principal) -> Page[CareRequestRead]:
        patient_id = principal.patient_id if principal.role == Role.patient else filters.patient_id
        status = filters.status.value if filters.status else None
        rows, total = self._requests.search(patient_id, status, filters.limit, filters.offset)
        return to_page(rows, total, filters, CareRequestRead)

    def get_care_request(self, request_id: int, principal: Principal) -> CareRequestRead:
        return CareRequestRead.model_validate(self._request_visible(request_id, principal))

    def update_care_request(self, request_id: int, body: CareRequestUpdate, principal: Principal) -> CareRequestRead:
        current = self._request_visible(request_id, principal)
        changes = body.model_dump(exclude_unset=True, mode="json")
        if changes.get("status") == CareRequestStatus.cancelled and current.status != CareRequestStatus.open:
            raise Conflict("request_not_open", f"Care request {request_id} is {current.status}; only open requests can be cancelled.")
        if not changes:
            return CareRequestRead.model_validate(current)
        with database_errors(self._session):
            row = self._requests.update(request_id, changes)
            self._session.commit()
        return CareRequestRead.model_validate(row)

    # ------------------------------------------------------------ booking (GFR-011 with the GFR-009 re-check)
    def book(self, body: AppointmentCreate, principal: Principal) -> AppointmentRead:
        request = self._request_visible(body.care_request_id, principal)
        doctor = self._doctors.get(body.doctor_id)
        if doctor is None:
            raise NotFound("Doctor", body.doctor_id)
        slot = self._doctors.get_slot(body.slot_id)
        if slot is None:
            raise NotFound("Slot", body.slot_id)
        if slot.doctor_id != body.doctor_id:
            raise ApiError(422, "slot_not_of_doctor", f"Slot {body.slot_id} belongs to doctor {slot.doctor_id}.")
        if request.specialty_code and doctor.specialty_code != request.specialty_code:
            raise ApiError(422, "wrong_specialty", f"Doctor {body.doctor_id} is not a {request.specialty_code} doctor.")
        v3 = is_v3(self._session)
        home_visit = request.modality == home_visit_modality(self._session)
        if home_visit and body.patrol_car_id is None:
            raise ApiError(422, "car_required", "A home visit needs a patrol_car_id.")
        if not home_visit and body.patrol_car_id is not None:
            raise ApiError(422, "car_not_allowed", "Only home visits use a patrol car.")

        start, end = slot.starts_at, slot.ends_at
        if not v3 and slot.slot_type != "regular":
            raise Conflict("unavailable", "Only regular slots can be selected for a care request.")
        with database_errors(self._session, overlap_code="booking_conflict"):
            # lock the request so two people cannot book it at the same moment
            status = self._session.execute(
                text("SELECT status FROM care_request WHERE request_id = :id FOR UPDATE"), {"id": request.request_id}
            ).scalar_one()
            if status != CareRequestStatus.open:
                raise Conflict("request_not_open", f"Care request {request.request_id} is already {status}.")
            self._check_free("doctor_id", body.doctor_id, start, end, "Doctor")
            self._check_free("patient_id", request.patient_id, start, end, "Patient")
            if not v3:
                free = self._doctors.free_regular_slots_for_request([slot.slot_id], request.patient_id)
                current = free.get(slot.slot_id)
                if current is None or (current.doctor_id, current.starts_at, current.ends_at) != (
                    slot.doctor_id, start, end,
                ):
                    raise Conflict("booking_conflict", "The selected time slot is no longer available.")
            if body.patrol_car_id is not None:
                self._check_free("patrol_car_id", body.patrol_car_id, start, end, "Patrol car")
                if not v3:
                    requirements = self._doctors.get_visit_slot(slot.slot_id)
                    if requirements is None or not PatrolCarRepository(self._session).available_for_visit(
                        None, request.location_id, start.astimezone(self._settings.tz),
                        end.astimezone(self._settings.tz), requirements.required_equipment_type,
                        patrol_car_id=body.patrol_car_id,
                    ):
                        raise Conflict("booking_conflict", "The patrol car, route, crew or equipment is no longer eligible.")
            values = dict(
                patient_id=request.patient_id, doctor_id=body.doctor_id, patrol_car_id=body.patrol_car_id,
                location_id=request.location_id, slot_id=body.slot_id, care_request_id=request.request_id,
                modality=request.modality, scheduled_start=start, scheduled_end=end, status=AppointmentStatus.requested.value,
            )
            if v3 and request.modality == "Remote":
                values["video_link"] = VIDEO_BASE + secrets.token_hex(5)
            appointment_id = self._appointments.insert(values)
            self._requests.update(request.request_id, {"status": CareRequestStatus.booked.value})
            self._session.commit()
        return self._to_read(self._appointments.get(appointment_id))

    def _check_free(self, column: str, resource_id: int, start, end, what: str) -> None:
        """GFR-009: busy with another active appointment, or an unavailability window -> 409."""
        clash = self._appointments.overlapping(column, resource_id, start, end)
        if clash:
            raise Conflict("booking_conflict", f"{what} {resource_id} already has appointment {clash[0].appointment_id} at that time.")
        if column != "patient_id" and self._unavailability.active_for(column, resource_id, start, end):
            raise Conflict("unavailable", f"{what} {resource_id} is marked unavailable at that time.")

    # ------------------------------------------------------------ appointments (ADM-001)
    def list_appointments(self, filters: AppointmentFilter, principal: Principal) -> Page[AppointmentRead]:
        day_start = day_end = None
        if filters.date is not None:
            day_start, day_end = local_day_bounds(filters.date, self._settings.tz)
        patient_id, doctor_id = filters.patient_id, filters.doctor_id
        if principal.role == Role.patient:
            patient_id = principal.patient_id
        elif principal.role == Role.doctor:
            doctor_id = principal.doctor_id
        rows, total = self._appointments.search(
            day_start, day_end, filters.area_id, patient_id, doctor_id, filters.patrol_car_id,
            filters.modality.value if filters.modality else None, filters.status.value if filters.status else None,
            filters.limit, filters.offset,
        )
        if principal.role == Role.crew:   # crew: only their car's visits
            rows = [r for r in rows if self._appointment_visible(r, principal)]
            total = len(rows)
        return to_page(rows, total, filters, AppointmentRead, self._to_read)

    def get_appointment(self, appointment_id: int, principal: Principal) -> AppointmentRead:
        row = self._appointments.get(appointment_id)
        if row is None or not self._appointment_visible(row, principal):
            raise NotFound("Appointment", appointment_id)
        return self._to_read(row)

    def update_appointment(self, appointment_id: int, body: AppointmentUpdate, principal: Principal) -> AppointmentRead:
        row = self._appointments.get(appointment_id)
        if row is None or not self._appointment_visible(row, principal):
            raise NotFound("Appointment", appointment_id)
        changes = body.model_dump(exclude_unset=True, mode="json")
        if principal.role == Role.patient and (set(changes) - {"status"} or changes.get("status") != "cancelled"):
            raise ApiError(403, "forbidden", "Patients can only cancel their own appointments.")
        if changes:
            with database_errors(self._session, overlap_code="booking_conflict"):
                self._appointments.update(appointment_id, changes)
                self._session.commit()
        return self._to_read(self._appointments.get(appointment_id))

    # ------------------------------------------------------------ doctor slots
    def list_slots(self, doctor_id: int, filters: SlotFilter) -> list[SlotRead]:
        if self._doctors.get(doctor_id) is None:
            raise NotFound("Doctor", doctor_id)
        rows = self._doctors.slots(doctor_id, filters.starts_from, filters.starts_before, filters.free_only)
        return [SlotRead.model_validate(r) for r in rows]

"""Graph & scheduling controller: care requests (PAT-002), options (GFR-007..010), booking (GFR-011),
appointments (ADM-001) and doctor slots."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from neo4j import Driver

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, D, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.graph import get_graph_driver
from app.schemas.common import Page, PathId
from app.schemas.enums import Role
from app.schemas.scheduling import (
    AlternativesQuery,
    AppointmentCreate,
    AppointmentFilter,
    AppointmentRead,
    AppointmentUpdate,
    BookingOptionList,
    CareRequestCreate,
    CareRequestFilter,
    CareRequestRead,
    CareRequestUpdate,
    CrewAppointmentRead,
    DoctorCandidateList,
    PatrolCarCandidateList,
    PatrolCarCandidateQuery,
    SlotFilter,
    SlotRead,
)
from app.services.booking_service import BookingService
from app.services.scheduling_service import SchedulingService

router = APIRouter(tags=["Graph & scheduling"], responses=PROTECTED_RESPONSES)

GraphDriver = Annotated[Driver, Depends(get_graph_driver)]


# ---------------------------------------------------------------- care requests
@router.post("/care-requests", status_code=status.HTTP_201_CREATED, dependencies=[allow(P, A)], responses=NOT_FOUND)
def create_care_request(body: CareRequestCreate, user: CurrentUser, db: DbSession, settings: AppSettings) -> CareRequestRead:
    """Submit a care request: patient, time window, modality, location, optional specialty or doctor. (PAT-002)

    Urgent needs use emergency alerts (RT-005) instead.
    """
    return BookingService(db, settings).create_care_request(body, user)


@router.get("/care-requests", dependencies=[allow(P, A)])
def list_care_requests(
    filters: Annotated[CareRequestFilter, Query()], user: CurrentUser, db: DbSession, settings: AppSettings
) -> Page[CareRequestRead]:
    """List care requests (patients see only their own). (PAT-002)"""
    return BookingService(db, settings).list_care_requests(filters, user)


@router.get("/care-requests/{request_id}", dependencies=[allow(P, A)], responses=NOT_FOUND)
def get_care_request(request_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings) -> CareRequestRead:
    """Get one care request. (PAT-002)"""
    return BookingService(db, settings).get_care_request(request_id, user)


@router.patch("/care-requests/{request_id}", dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT)
def update_care_request(request_id: PathId, body: CareRequestUpdate, user: CurrentUser, db: DbSession, settings: AppSettings) -> CareRequestRead:
    """Cancel an open care request or edit its notes. (PAT-002)"""
    return BookingService(db, settings).update_care_request(request_id, body, user)


@router.get("/care-requests/{request_id}/doctor-candidates", dependencies=[allow(P, A)], responses=NOT_FOUND)
def list_doctor_candidates(
    request_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings, graph: GraphDriver,
) -> DoctorCandidateList:
    """Doctors with the specialty, practising in the patient's area, with a free slot in the window. (GFR-007, GFR-009, GFR-005)

    Cypher: Patient -LIVES_AT-> Location -IN_AREA-> Area <-PRACTICES_IN- Doctor -HAS_SLOT->
    free TimeSlot; busy and unavailable doctors are excluded (GFR-009). Ranked by fit to the
    requested time, then by a previous TREATED relationship.
    """
    return SchedulingService(db, graph, settings).list_doctor_candidates(request_id, user)


@router.get("/care-requests/{request_id}/patrol-car-candidates", dependencies=[allow(A)], responses=NOT_FOUND)
def list_patrol_car_candidates(
    request_id: PathId, query: Annotated[PatrolCarCandidateQuery, Query()], user: CurrentUser,
    db: DbSession, settings: AppSettings, graph: GraphDriver,
) -> PatrolCarCandidateList:
    """Patrol cars eligible for a home visit in a candidate slot. (GFR-008, GFR-009)

    PatrolCar -COVERS-> the patient's Area at the slot time, STAFFED_BY crew on shift,
    CARRIES the specialty's required equipment, not busy and not unavailable (RT-009).
    """
    return SchedulingService(db, graph, settings).list_patrol_car_candidates(request_id, query.slot_id, user)


@router.get("/care-requests/{request_id}/options", dependencies=[allow(P, A)], responses=NOT_FOUND)
def list_booking_options(
    request_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings, graph: GraphDriver,
) -> BookingOptionList:
    """All feasible doctor + slot (+ car) combinations, with alternatives. (GFR-010, GFR-007, GFR-008, GFR-009, GFR-005)

    Options are labelled `as_requested` or `alternative` (nearest other times with the
    same doctor, other qualified doctors at the requested time). This is the main graph
    query of the demo.
    """
    return SchedulingService(db, graph, settings).list_options(request_id, user)


# ---------------------------------------------------------------- appointments
@router.post("/appointments", status_code=status.HTTP_201_CREATED, dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT)
def book_appointment(body: AppointmentCreate, user: CurrentUser, db: DbSession, settings: AppSettings) -> AppointmentRead:
    """Book an option as an appointment in PostgreSQL, re-checking conflicts. (GFR-011)

    One transaction; the EXCLUDE constraints on `appointment` turn a double booking into
    409 `booking_conflict`. The graph picks the booking up through the outbox (GFR-004).
    """
    return BookingService(db, settings).book(body, user)


@router.get("/appointments", dependencies=[allow(A, D, C, P)])
def list_appointments(
    filters: Annotated[AppointmentFilter, Query()], user: CurrentUser, db: DbSession, settings: AppSettings
) -> Page[AppointmentRead] | Page[CrewAppointmentRead]:
    """Visits of a day with the patrol car, crew and doctor assigned to each. (ADM-001)

    Patients see their own visits, doctors see theirs, and crew receive only
    the address, car, schedule and status for their assigned visits (SY-002).
    """
    page = BookingService(db, settings).list_appointments(filters, user)
    if user.role == Role.crew:
        return Page[CrewAppointmentRead](
            items=[CrewAppointmentRead.model_validate(item) for item in page.items],
            total=page.total, limit=page.limit, offset=page.offset,
        )
    return page


@router.get("/appointments/{appointment_id}", dependencies=[allow(A, D, C, P)], responses=NOT_FOUND)
def get_appointment(
    appointment_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings,
) -> AppointmentRead | CrewAppointmentRead:
    """Get one authorized appointment. Crew receive only visit logistics. (ADM-001, SY-002)"""
    appointment = BookingService(db, settings).get_appointment(appointment_id, user)
    if user.role == Role.crew:
        return CrewAppointmentRead.model_validate(appointment)
    return appointment


@router.patch("/appointments/{appointment_id}", dependencies=[allow(A, D, P)], responses=NOT_FOUND_OR_CONFLICT)
def update_appointment(appointment_id: PathId, body: AppointmentUpdate, user: CurrentUser, db: DbSession, settings: AppSettings) -> AppointmentRead:
    """Confirm, cancel, complete, re-triage or replace an appointment. (GFR-011, RT-012, SY-001)

    To reschedule, send the slot_id and optionally the doctor_id and patrol_car_id from an alternative.
    The response is the newly created appointment. A conflicting replacement leaves the original intact.
    """
    return BookingService(db, settings).update_appointment(appointment_id, body, user)


@router.get("/appointments/{appointment_id}/alternatives", dependencies=[allow(P, A)], responses=NOT_FOUND)
def list_appointment_alternatives(
    appointment_id: PathId, query: Annotated[AlternativesQuery, Query()], user: CurrentUser,
    db: DbSession, settings: AppSettings, graph: GraphDriver,
) -> BookingOptionList:
    """Alternative options for an existing appointment, e.g. after the doctor became unavailable. (GFR-010, RT-008, RT-012)"""
    return SchedulingService(db, graph, settings).list_appointment_alternatives(appointment_id, query, user)


# ---------------------------------------------------------------- slots
@router.get("/doctors/{doctor_id}/slots", dependencies=[allow()], responses=NOT_FOUND)
def list_doctor_slots(
    doctor_id: PathId, filters: Annotated[SlotFilter, Query()], db: DbSession, settings: AppSettings
) -> list[SlotRead]:
    """A doctor's generated time slots, optionally only free ones. (GFR-007, RT-008)

    Slots are generated for the next 14 days from `doctor_availability` by a worker job;
    they are the source of the graph's TimeSlot nodes (GFR-001).
    """
    return BookingService(db, settings).list_slots(doctor_id, filters)

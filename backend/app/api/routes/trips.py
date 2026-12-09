"""Patrol-car pickups to the hospital (PAT-003, v3 schema only) and the urgent doctor for an emergency (GFR-013)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from neo4j import Driver

from app.api.deps import CONFLICT, NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.graph import get_graph_driver
from app.schemas.common import Page, PathId
from app.schemas.trips import (
    DoctorAssignmentCreate,
    DoctorAssignmentRead,
    PickupProposal,
    PickupProposalQuery,
    TripCreate,
    TripFilter,
    TripRead,
    TripUpdate,
    UrgentDoctorCandidateList,
    UrgentDoctorQuery,
)
from app.services.trip_service import TripService
from app.services.urgent_doctor_service import UrgentDoctorService

router = APIRouter(tags=["Pickups & urgent doctor (v3)"], responses=PROTECTED_RESPONSES)

GraphDriver = Annotated[Driver, Depends(get_graph_driver)]


# ---------------------------------------------------------------- pickups (PAT-003)
@router.get("/appointments/{appointment_id}/pickup-proposal", dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT)
def propose_pickup(
    appointment_id: PathId, query: Annotated[PickupProposalQuery, Query()], user: CurrentUser, db: DbSession,
    settings: AppSettings,
) -> PickupProposal:
    """Propose a pickup for a hospital appointment: pickup time and an eligible car. (PAT-003, SD-005, GFR-008)

    Pickup time = appointment start - road travel time to the hospital - 15 minutes. Nothing is saved.
    """
    return TripService(db, settings).propose(appointment_id, query, user)


@router.post("/trips", status_code=status.HTTP_201_CREATED, dependencies=[allow(P, A)], responses=NOT_FOUND_OR_CONFLICT)
def create_trip(body: TripCreate, user: CurrentUser, db: DbSession, settings: AppSettings) -> TripRead:
    """Request a pickup for a booked hospital appointment; a car is assigned if one is free. (PAT-003, RT-011)

    One patient per trip, one way only; one open pickup per appointment (409 `duplicate`).
    """
    return TripService(db, settings).create(body, user)


@router.get("/trips", dependencies=[allow(A, C, P)])
def list_trips(filters: Annotated[TripFilter, Query()], user: CurrentUser, db: DbSession, settings: AppSettings) -> Page[TripRead]:
    """List pickups and emergency transports (patients see their own, crew their car's). (PAT-003, ADM-001)"""
    return TripService(db, settings).list_trips(filters, user)


@router.get("/trips/{trip_id}", dependencies=[allow(A, C, P)], responses=NOT_FOUND)
def get_trip(trip_id: PathId, user: CurrentUser, db: DbSession, settings: AppSettings) -> TripRead:
    """Get one trip. (PAT-003)"""
    return TripService(db, settings).get(trip_id, user)


@router.patch("/trips/{trip_id}", dependencies=[allow(A, C, P)], responses=NOT_FOUND_OR_CONFLICT)
def update_trip(trip_id: PathId, body: TripUpdate, user: CurrentUser, db: DbSession, settings: AppSettings) -> TripRead:
    """Move a trip along (crew), cancel it (patient) or assign a car (administrator). (PAT-003, RT-011)"""
    return TripService(db, settings).update(trip_id, body, user)


# ---------------------------------------------------------------- urgent doctor (GFR-013)
@router.get("/emergency-alerts/{alert_id}/doctor-candidates", dependencies=[allow(A)], responses=NOT_FOUND)
def list_urgent_doctor_candidates(
    alert_id: PathId, query: Annotated[UrgentDoctorQuery, Query()], db: DbSession, settings: AppSettings
) -> UrgentDoctorCandidateList:
    """Doctors for an emergency: the doctor riding in the given car first, then doctors on duty now, free ones first. (GFR-013)"""
    return UrgentDoctorService(db, settings).candidates(alert_id, query)


@router.post(
    "/emergency-alerts/{alert_id}/doctor-assignment",
    status_code=status.HTTP_201_CREATED,
    dependencies=[allow(A)],
    responses={**NOT_FOUND, **CONFLICT},
)
def assign_urgent_doctor(
    alert_id: PathId, body: DoctorAssignmentCreate, user: CurrentUser, db: DbSession, settings: AppSettings,
    graph: GraphDriver,
) -> DoctorAssignmentRead:
    """Assign the doctor who rides in the dispatched car to the emergency. (GFR-013, SY-001)

    Creates the urgent home-visit appointment (triage = urgency), moves the doctor's and the car's
    bookings in the way to their best alternatives (GFR-010) and notifies those patients (RT-012),
    the doctor and the crew, and logs the change.
    """
    return UrgentDoctorService(db, settings, graph).assign(alert_id, body, user)

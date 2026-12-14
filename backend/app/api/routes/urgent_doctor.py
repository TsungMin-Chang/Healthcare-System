"""The urgent doctor for an emergency (GFR-013)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from neo4j import Driver

from app.api.deps import CONFLICT, NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, C, P, allow
from app.api.session import AppSettings, CurrentUser, DbSession
from app.core.graph import get_graph_driver
from app.schemas.common import Page, PathId
from app.schemas.urgent_doctor import DoctorAssignmentCreate, DoctorAssignmentRead, UrgentDoctorCandidateList, UrgentDoctorQuery
from app.services.urgent_doctor_service import UrgentDoctorService

router = APIRouter(tags=["Urgent doctor"], responses=PROTECTED_RESPONSES)

GraphDriver = Annotated[Driver, Depends(get_graph_driver)]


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

"""Patients controller (PAT-001) and patient locations (SD-001)."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import NOT_FOUND, PROTECTED_RESPONSES, A, D, P, allow
from app.core.errors import NotImplementedYet
from app.schemas.common import Page, PathId
from app.schemas.patients import (
    PatientCreate,
    PatientFilter,
    PatientLocationCreate,
    PatientLocationRead,
    PatientLocationUpdate,
    PatientRead,
    PatientUpdate,
)

router = APIRouter(prefix="/patients", tags=["Patients"], responses=PROTECTED_RESPONSES)


@router.get("", dependencies=[allow(A, D)])
def list_patients(filters: Annotated[PatientFilter, Query()]) -> Page[PatientRead]:
    """List patients, optionally searching by name. (PAT-001)

    Doctors only see patients they have appointments with (SY-002).
    """
    raise NotImplementedYet()


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[allow(A)])
def create_patient(body: PatientCreate) -> PatientRead:
    """Register a patient after the privacy notice was acknowledged. (PAT-001, DM-008, SD-001)

    In one transaction: insert `patient` (national ID stored only as a hash), the
    `notice_ack` for `privacy_notice_version`, the optional home location
    (`location` + primary `patient_location`), and the optional patient login.
    """
    raise NotImplementedYet()


@router.get("/{patient_id}", dependencies=[allow(A, D, P)], responses=NOT_FOUND)
def get_patient(patient_id: PathId) -> PatientRead:
    """Get one patient's registration details. Patients may only read their own. (PAT-001)"""
    raise NotImplementedYet()


@router.patch("/{patient_id}", dependencies=[allow(A, P)], responses=NOT_FOUND)
def update_patient(patient_id: PathId, body: PatientUpdate) -> PatientRead:
    """Update contact, guardian and identity details. Patients may only update their own. (PAT-001)"""
    raise NotImplementedYet()


@router.get("/{patient_id}/locations", dependencies=[allow(A, D, P)], responses=NOT_FOUND)
def list_patient_locations(patient_id: PathId) -> list[PatientLocationRead]:
    """List the patient's locations with their validity intervals. (SD-001, PAT-001)"""
    raise NotImplementedYet()


@router.post(
    "/{patient_id}/locations", status_code=status.HTTP_201_CREATED, dependencies=[allow(A, P)], responses=NOT_FOUND
)
def add_patient_location(patient_id: PathId, body: PatientLocationCreate) -> PatientLocationRead:
    """Add a location for the patient; a new primary location ends the previous one. (SD-001, PAT-001)

    Validates the point (`ST_IsValid`, SRID 4326, inside the study region).
    """
    raise NotImplementedYet()


@router.patch("/{patient_id}/locations/{patient_location_id}", dependencies=[allow(A, P)], responses=NOT_FOUND)
def update_patient_location(
    patient_id: PathId, patient_location_id: PathId, body: PatientLocationUpdate
) -> PatientLocationRead:
    """Relabel a patient location, make it primary, or end its validity. (SD-001)"""
    raise NotImplementedYet()

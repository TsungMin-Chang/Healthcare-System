"""Admin controller (ADM-002): doctors, clinics, specialties, patrol cars, crew, equipment,
shifts, equipment assignments; user accounts and the login log (SY-002).

Master data is deactivated (PATCH status / is_active), not deleted, because appointments,
routes and logs reference it. Assignment-style rows (shifts, car equipment, weekly
availability) can be deleted.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import NOT_FOUND, NOT_FOUND_OR_CONFLICT, PROTECTED_RESPONSES, A, allow
from app.core.database import get_db_session
from app.core.errors import NotImplementedYet, problem_responses
from app.core.security import Principal, get_current_principal
from app.schemas.admin import (
    AuthLogFilter,
    AuthLogRead,
    CarEquipmentCreate,
    CarEquipmentRead,
    CarEquipmentUpdate,
    ClinicCreate,
    ClinicRead,
    ClinicUpdate,
    CrewAssignmentCreate,
    CrewAssignmentFilter,
    CrewAssignmentRead,
    CrewMemberCreate,
    CrewMemberFilter,
    CrewMemberRead,
    CrewMemberUpdate,
    DoctorAvailabilityCreate,
    DoctorAvailabilityRead,
    DoctorCreate,
    DoctorFilter,
    DoctorRead,
    DoctorUpdate,
    EquipmentCreate,
    EquipmentFilter,
    EquipmentRead,
    EquipmentUpdate,
    PatrolCarCreate,
    PatrolCarFilter,
    PatrolCarRead,
    PatrolCarUpdate,
    SpecialtyCreate,
    SpecialtyRead,
    UserCreate,
    UserFilter,
    UserRead,
    UserUpdate,
)
from app.schemas.common import Page, PageQuery, PathId
from app.services.admin_service import AdminService

router = APIRouter(tags=["Admin"], responses=PROTECTED_RESPONSES)
CREATED = status.HTTP_201_CREATED
NO_CONTENT = status.HTTP_204_NO_CONTENT
DUPLICATE = problem_responses(409)


def get_admin_service(session: Annotated[Session, Depends(get_db_session)]) -> AdminService:
    return AdminService(session)


Service = Annotated[AdminService, Depends(get_admin_service)]
CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


# ---------------------------------------------------------------- specialties
@router.get("/specialties", dependencies=[allow()])
def list_specialties() -> list[SpecialtyRead]:
    """Medical specialties and the equipment type a home visit needs. (ADM-002, GFR-007)"""
    raise NotImplementedYet()


@router.post("/specialties", status_code=CREATED, dependencies=[allow(A)], responses=DUPLICATE)
def create_specialty(body: SpecialtyCreate) -> SpecialtyRead:
    """Add a specialty. (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- clinics
@router.get("/clinics", dependencies=[allow()])
def list_clinics(page: Annotated[PageQuery, Query()]) -> Page[ClinicRead]:
    """List clinics. (ADM-002)"""
    raise NotImplementedYet()


@router.post("/clinics", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND)
def create_clinic(body: ClinicCreate) -> ClinicRead:
    """Add a clinic at an existing location. (ADM-002)"""
    raise NotImplementedYet()


@router.get("/clinics/{clinic_id}", dependencies=[allow()], responses=NOT_FOUND)
def get_clinic(clinic_id: PathId) -> ClinicRead:
    """Get one clinic. (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/clinics/{clinic_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_clinic(clinic_id: PathId, body: ClinicUpdate) -> ClinicRead:
    """Update a clinic. (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- doctors and weekly availability
@router.get("/doctors", dependencies=[allow()])
def list_doctors(filters: Annotated[DoctorFilter, Query()]) -> Page[DoctorRead]:
    """List doctors by specialty, clinic or practice area. (ADM-002)"""
    raise NotImplementedYet()


@router.post("/doctors", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def create_doctor(body: DoctorCreate) -> DoctorRead:
    """Add a doctor (license number is unique). (ADM-002)"""
    raise NotImplementedYet()


@router.get("/doctors/{doctor_id}", dependencies=[allow()], responses=NOT_FOUND)
def get_doctor(doctor_id: PathId) -> DoctorRead:
    """Get one doctor. (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/doctors/{doctor_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_doctor(doctor_id: PathId, body: DoctorUpdate) -> DoctorRead:
    """Update a doctor's specialty, clinic, practice area or contacts. (ADM-002)"""
    raise NotImplementedYet()


@router.get("/doctors/{doctor_id}/availabilities", dependencies=[allow()], responses=NOT_FOUND)
def list_doctor_availabilities(doctor_id: PathId) -> list[DoctorAvailabilityRead]:
    """A doctor's weekly availability pattern (source of the generated slots). (ADM-002)"""
    raise NotImplementedYet()


@router.post(
    "/doctors/{doctor_id}/availabilities", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT
)
def add_doctor_availability(doctor_id: PathId, body: DoctorAvailabilityCreate) -> DoctorAvailabilityRead:
    """Add a weekly availability window. (ADM-002)"""
    raise NotImplementedYet()


@router.delete(
    "/doctors/{doctor_id}/availabilities/{availability_id}",
    status_code=NO_CONTENT,
    dependencies=[allow(A)],
    responses=NOT_FOUND,
)
def delete_doctor_availability(doctor_id: PathId, availability_id: PathId) -> None:
    """Remove a weekly availability window (future free slots are regenerated). (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- patrol cars and their equipment
@router.get("/patrol-cars", dependencies=[allow(A)])
def list_patrol_cars(filters: Annotated[PatrolCarFilter, Query()]) -> Page[PatrolCarRead]:
    """List the fleet. (ADM-002)"""
    raise NotImplementedYet()


@router.post("/patrol-cars", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def create_patrol_car(body: PatrolCarCreate) -> PatrolCarRead:
    """Register a patrol car (plate number is unique). (ADM-002, SD-001)"""
    raise NotImplementedYet()


@router.get("/patrol-cars/{patrol_car_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def get_patrol_car(patrol_car_id: PathId) -> PatrolCarRead:
    """Get one patrol car with its last known position. (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/patrol-cars/{patrol_car_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_patrol_car(patrol_car_id: PathId, body: PatrolCarUpdate) -> PatrolCarRead:
    """Update a car's model, depot or status. (ADM-002)"""
    raise NotImplementedYet()


@router.get("/patrol-cars/{patrol_car_id}/equipment", dependencies=[allow(A)], responses=NOT_FOUND)
def list_car_equipment(patrol_car_id: PathId) -> list[CarEquipmentRead]:
    """Equipment carried by a car, with quantity, expiry and status. (ADM-002, GFR-008)"""
    raise NotImplementedYet()


@router.post(
    "/patrol-cars/{patrol_car_id}/equipment", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT
)
def add_car_equipment(patrol_car_id: PathId, body: CarEquipmentCreate) -> CarEquipmentRead:
    """Assign equipment to a car (one row per car and equipment). (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/patrol-cars/{patrol_car_id}/equipment/{car_equipment_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_car_equipment(patrol_car_id: PathId, car_equipment_id: PathId, body: CarEquipmentUpdate) -> CarEquipmentRead:
    """Update quantity, expiry or status of a car's equipment. (ADM-002)"""
    raise NotImplementedYet()


@router.delete(
    "/patrol-cars/{patrol_car_id}/equipment/{car_equipment_id}",
    status_code=NO_CONTENT,
    dependencies=[allow(A)],
    responses=NOT_FOUND,
)
def remove_car_equipment(patrol_car_id: PathId, car_equipment_id: PathId) -> None:
    """Remove equipment from a car. (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- crew members and shifts
@router.get("/crew-members", dependencies=[allow(A)])
def list_crew_members(filters: Annotated[CrewMemberFilter, Query()]) -> Page[CrewMemberRead]:
    """List crew members. (ADM-002)"""
    raise NotImplementedYet()


@router.post("/crew-members", status_code=CREATED, dependencies=[allow(A)])
def create_crew_member(body: CrewMemberCreate) -> CrewMemberRead:
    """Add a crew member (driver, paramedic or nurse). (ADM-002)"""
    raise NotImplementedYet()


@router.get("/crew-members/{crew_member_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def get_crew_member(crew_member_id: PathId) -> CrewMemberRead:
    """Get one crew member. (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/crew-members/{crew_member_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_crew_member(crew_member_id: PathId, body: CrewMemberUpdate) -> CrewMemberRead:
    """Update or deactivate a crew member. (ADM-002)"""
    raise NotImplementedYet()


@router.get("/crew-assignments", dependencies=[allow(A)])
def list_crew_assignments(filters: Annotated[CrewAssignmentFilter, Query()]) -> Page[CrewAssignmentRead]:
    """Crew shifts on cars, by car, crew member or day. (ADM-002, ADM-001)"""
    raise NotImplementedYet()


@router.post("/crew-assignments", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def create_crew_assignment(body: CrewAssignmentCreate) -> CrewAssignmentRead:
    """Put a crew member on a car for a shift; overlapping shifts return 409 `shift_overlap`. (ADM-002)"""
    raise NotImplementedYet()


@router.delete("/crew-assignments/{assignment_id}", status_code=NO_CONTENT, dependencies=[allow(A)], responses=NOT_FOUND)
def delete_crew_assignment(assignment_id: PathId) -> None:
    """Remove a crew shift. (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- equipment catalogue
@router.get("/equipment", dependencies=[allow(A)])
def list_equipment(filters: Annotated[EquipmentFilter, Query()]) -> Page[EquipmentRead]:
    """Equipment catalogue. (ADM-002)"""
    raise NotImplementedYet()


@router.post("/equipment", status_code=CREATED, dependencies=[allow(A)])
def create_equipment(body: EquipmentCreate) -> EquipmentRead:
    """Add an equipment item to the catalogue. (ADM-002)"""
    raise NotImplementedYet()


@router.get("/equipment/{equipment_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def get_equipment(equipment_id: PathId) -> EquipmentRead:
    """Get one equipment item. (ADM-002)"""
    raise NotImplementedYet()


@router.patch("/equipment/{equipment_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def update_equipment(equipment_id: PathId, body: EquipmentUpdate) -> EquipmentRead:
    """Update an equipment item. (ADM-002)"""
    raise NotImplementedYet()


# ---------------------------------------------------------------- user accounts and login log
@router.get("/users", dependencies=[allow(A)])
def list_users(filters: Annotated[UserFilter, Query()], service: Service) -> Page[UserRead]:
    """List user accounts by role and status. (SY-002)"""
    return service.list_users(filters)


@router.post("/users", status_code=CREATED, dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def create_user(body: UserCreate, service: Service) -> UserRead:
    """Create an account; the linked doctor/crew/patient must match the role. Passwords are Argon2-hashed. (SY-002)

    409 `username_taken`, or `account_exists` when the doctor/crew member/patient already has an account.
    """
    return service.create_user(body)


@router.get("/users/{user_id}", dependencies=[allow(A)], responses=NOT_FOUND)
def get_user(user_id: PathId, service: Service) -> UserRead:
    """Get one account. (SY-002)"""
    return service.get_user(user_id)


@router.patch("/users/{user_id}", dependencies=[allow(A)], responses=NOT_FOUND_OR_CONFLICT)
def update_user(user_id: PathId, body: UserUpdate, service: Service, principal: CurrentPrincipal) -> UserRead:
    """Reset a password or (de)activate an account. (SY-002)

    A password reset or a deactivation ends the user's open sessions at once.
    409 `cannot_deactivate_self` when administrators try to deactivate their own account.
    """
    return service.update_user(user_id, body, principal)


@router.get("/auth-logs", dependencies=[allow(A)])
def list_auth_logs(filters: Annotated[AuthLogFilter, Query()], service: Service) -> Page[AuthLogRead]:
    """Login, logout and failed-login events, newest first. (SY-002)"""
    return service.list_auth_logs(filters)

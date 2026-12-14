"""Master data (ADM-002): specialties, clinics, doctors and their weekly availability, patrol cars
and their equipment, crew members and shifts, the equipment catalogue.

Mostly CRUD over the matching repositories. Database constraint errors become API errors in
`database_errors` (unique -> 409, missing reference -> 404, overlapping shift -> 409 `shift_overlap`).
Master data is deactivated (status), not deleted, because appointments, routes and logs point to it.

User accounts and the login log (SY-002) are here too; login and logout are in `auth_service.py`.
"""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import Conflict, NotFound
from app.core.security import Principal, hash_password
from app.core.timeutils import local_day_bounds
from app.repositories.postgres.clinic_repository import ClinicRepository
from app.repositories.postgres.crew_repository import CrewRepository
from app.repositories.postgres.doctor_repository import DoctorRepository
from app.repositories.postgres.equipment_repository import EquipmentRepository
from app.repositories.postgres.patrol_car_repository import PatrolCarRepository
from app.repositories.postgres.user_repository import UserRepository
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
from app.schemas.common import Page, PageQuery
from app.schemas.enums import CrewStatus
from app.services.paging import to_page

_LINKS = ("doctor_id", "crew_member_id", "patient_id")


def _car_equipment(row) -> CarEquipmentRead:
    """Flat repository row -> CarEquipmentRead with a nested EquipmentRead."""
    return CarEquipmentRead(
        car_equipment_id=row.car_equipment_id,
        patrol_car_id=row.patrol_car_id,
        quantity=row.quantity,
        expiration_date=row.expiration_date,
        status=row.status,
        updated_at=row.updated_at,
        equipment=EquipmentRead(
            equipment_id=row.equipment_id,
            name=row.name,
            equipment_type=row.equipment_type,
            description=row.description,
            updated_at=row.equipment_updated_at,
        ),
    )


class AdminService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._clinics = ClinicRepository(session)
        self._doctors = DoctorRepository(session)
        self._cars = PatrolCarRepository(session)
        self._crew = CrewRepository(session)
        self._equipment = EquipmentRepository(session)
        self._users = UserRepository(session)

    def _save(self, action, overlap_code: str = "overlap"):
        """Run one repository write in a transaction and commit it."""
        with database_errors(self._session, overlap_code):
            row = action()
            self._session.commit()
        return row

    # ------------------------------------------------------------ specialties
    def list_specialties(self) -> list[SpecialtyRead]:
        return [SpecialtyRead.model_validate(r) for r in self._doctors.list_specialties()]

    def create_specialty(self, body: SpecialtyCreate) -> SpecialtyRead:
        row = self._save(lambda: self._doctors.create_specialty(body.model_dump(mode="json")))
        return SpecialtyRead.model_validate(row)

    # ------------------------------------------------------------ clinics
    def list_clinics(self, page: PageQuery) -> Page[ClinicRead]:
        rows, total = self._clinics.search(page.limit, page.offset)
        return to_page(rows, total, page, ClinicRead)

    def get_clinic(self, clinic_id: int) -> ClinicRead:
        row = self._clinics.get(clinic_id)
        if row is None:
            raise NotFound("Clinic", clinic_id)
        return ClinicRead.model_validate(row)

    def create_clinic(self, body: ClinicCreate) -> ClinicRead:
        row = self._save(lambda: self._clinics.create(body.model_dump(mode="json")))
        return ClinicRead.model_validate(row)

    def update_clinic(self, clinic_id: int, body: ClinicUpdate) -> ClinicRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        row = self._save(lambda: self._clinics.update(clinic_id, changes)) if changes else self._clinics.get(clinic_id)
        if row is None:
            raise NotFound("Clinic", clinic_id)
        return ClinicRead.model_validate(row)

    # ------------------------------------------------------------ doctors
    def list_doctors(self, filters: DoctorFilter) -> Page[DoctorRead]:
        rows, total = self._doctors.search(
            filters.specialty_code, filters.clinic_id, filters.practice_area_id, filters.limit, filters.offset
        )
        return to_page(rows, total, filters, DoctorRead)

    def get_doctor(self, doctor_id: int) -> DoctorRead:
        row = self._doctors.get(doctor_id)
        if row is None:
            raise NotFound("Doctor", doctor_id)
        return DoctorRead.model_validate(row)

    def create_doctor(self, body: DoctorCreate) -> DoctorRead:
        row = self._save(lambda: self._doctors.create(body.model_dump(mode="json")))
        return DoctorRead.model_validate(row)

    def update_doctor(self, doctor_id: int, body: DoctorUpdate) -> DoctorRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        row = self._save(lambda: self._doctors.update(doctor_id, changes)) if changes else self._doctors.get(doctor_id)
        if row is None:
            raise NotFound("Doctor", doctor_id)
        return DoctorRead.model_validate(row)

    # ------------------------------------------------------------ doctor weekly availability
    def list_availabilities(self, doctor_id: int) -> list[DoctorAvailabilityRead]:
        self.get_doctor(doctor_id)
        return [DoctorAvailabilityRead.model_validate(r) for r in self._doctors.list_availabilities(doctor_id)]

    def add_availability(self, doctor_id: int, body: DoctorAvailabilityCreate) -> DoctorAvailabilityRead:
        self.get_doctor(doctor_id)
        if self._doctors.availability_overlaps(doctor_id, body.day_of_week, body.start_time, body.end_time):
            raise Conflict("availability_overlap", "This window overlaps another availability window of the doctor.")
        if body.patrol_car_id is not None:
            if self._cars.get(body.patrol_car_id) is None:
                raise NotFound("Patrol car", body.patrol_car_id)
            if self._doctors.car_hours_overlap(
                body.patrol_car_id, doctor_id, body.day_of_week, body.start_time, body.end_time,
            ):
                raise Conflict("car_has_doctor", "Another doctor rides in this patrol car during these hours.")
        row = self._save(lambda: self._doctors.add_availability(doctor_id, body.model_dump(mode="json")))
        return DoctorAvailabilityRead.model_validate(row)

    def delete_availability(self, doctor_id: int, availability_id: int) -> None:
        if not self._save(lambda: self._doctors.delete_availability(doctor_id, availability_id)):
            raise NotFound("Availability", availability_id)

    # ------------------------------------------------------------ patrol cars
    def list_patrol_cars(self, filters: PatrolCarFilter) -> Page[PatrolCarRead]:
        status = filters.status.value if filters.status else None
        rows, total = self._cars.search(status, filters.limit, filters.offset)
        return to_page(rows, total, filters, PatrolCarRead)

    def get_patrol_car(self, patrol_car_id: int) -> PatrolCarRead:
        row = self._cars.get(patrol_car_id)
        if row is None:
            raise NotFound("Patrol car", patrol_car_id)
        return PatrolCarRead.model_validate(row)

    def create_patrol_car(self, body: PatrolCarCreate) -> PatrolCarRead:
        row = self._save(lambda: self._cars.create(body.model_dump(mode="json")))
        return PatrolCarRead.model_validate(row)

    def update_patrol_car(self, patrol_car_id: int, body: PatrolCarUpdate) -> PatrolCarRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        row = self._save(lambda: self._cars.update(patrol_car_id, changes)) if changes else self._cars.get(patrol_car_id)
        if row is None:
            raise NotFound("Patrol car", patrol_car_id)
        return PatrolCarRead.model_validate(row)

    # ------------------------------------------------------------ equipment carried by a car (GFR-008)
    def list_car_equipment(self, patrol_car_id: int) -> list[CarEquipmentRead]:
        self.get_patrol_car(patrol_car_id)
        return [_car_equipment(r) for r in self._cars.list_equipment(patrol_car_id)]

    def add_car_equipment(self, patrol_car_id: int, body: CarEquipmentCreate) -> CarEquipmentRead:
        self.get_patrol_car(patrol_car_id)
        row = self._save(lambda: self._cars.add_equipment(patrol_car_id, body.model_dump(mode="json")))
        return _car_equipment(row)

    def update_car_equipment(self, patrol_car_id: int, car_equipment_id: int, body: CarEquipmentUpdate) -> CarEquipmentRead:
        if self._cars.get_equipment(patrol_car_id, car_equipment_id) is None:
            raise NotFound("Car equipment", car_equipment_id)
        changes = body.model_dump(exclude_unset=True, mode="json")
        if changes:
            row = self._save(lambda: self._cars.update_equipment(patrol_car_id, car_equipment_id, changes))
        else:
            row = self._cars.get_equipment(patrol_car_id, car_equipment_id)
        return _car_equipment(row)

    def remove_car_equipment(self, patrol_car_id: int, car_equipment_id: int) -> None:
        if not self._save(lambda: self._cars.remove_equipment(patrol_car_id, car_equipment_id)):
            raise NotFound("Car equipment", car_equipment_id)

    # ------------------------------------------------------------ crew members
    def list_crew_members(self, filters: CrewMemberFilter) -> Page[CrewMemberRead]:
        rows, total = self._crew.search(
            filters.role.value if filters.role else None,
            filters.status.value if filters.status else None,
            filters.limit,
            filters.offset,
        )
        return to_page(rows, total, filters, CrewMemberRead)

    def get_crew_member(self, crew_member_id: int) -> CrewMemberRead:
        row = self._crew.get(crew_member_id)
        if row is None:
            raise NotFound("Crew member", crew_member_id)
        return CrewMemberRead.model_validate(row)

    def create_crew_member(self, body: CrewMemberCreate) -> CrewMemberRead:
        row = self._save(lambda: self._crew.create(body.model_dump(mode="json")))
        return CrewMemberRead.model_validate(row)

    def update_crew_member(self, crew_member_id: int, body: CrewMemberUpdate) -> CrewMemberRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        row = self._save(lambda: self._crew.update(crew_member_id, changes)) if changes else self._crew.get(crew_member_id)
        if row is None:
            raise NotFound("Crew member", crew_member_id)
        return CrewMemberRead.model_validate(row)

    # ------------------------------------------------------------ crew shifts
    def list_crew_assignments(self, filters: CrewAssignmentFilter) -> Page[CrewAssignmentRead]:
        day_start = day_end = None
        if filters.date is not None:
            day_start, day_end = local_day_bounds(filters.date, self._settings.tz)
        rows, total = self._crew.search_assignments(
            filters.patrol_car_id, filters.crew_member_id, day_start, day_end, filters.limit, filters.offset
        )
        return to_page(rows, total, filters, CrewAssignmentRead)

    def create_crew_assignment(self, body: CrewAssignmentCreate) -> CrewAssignmentRead:
        self.get_patrol_car(body.patrol_car_id)
        crew = self.get_crew_member(body.crew_member_id)
        if crew.status != CrewStatus.active:
            raise Conflict("crew_inactive", f"Crew member {body.crew_member_id} is inactive.")
        values = {
            "patrol_car_id": body.patrol_car_id,
            "crew_member_id": body.crew_member_id,
            "shift_start": body.starts_at,
            "shift_end": body.ends_at,
        }
        row = self._save(lambda: self._crew.create_assignment(values), overlap_code="shift_overlap")
        return CrewAssignmentRead.model_validate(row)

    def delete_crew_assignment(self, assignment_id: int) -> None:
        if not self._save(lambda: self._crew.delete_assignment(assignment_id)):
            raise NotFound("Crew assignment", assignment_id)

    # ------------------------------------------------------------ equipment catalogue
    def list_equipment(self, filters: EquipmentFilter) -> Page[EquipmentRead]:
        rows, total = self._equipment.search(filters.equipment_type, filters.limit, filters.offset)
        return to_page(rows, total, filters, EquipmentRead)

    def get_equipment(self, equipment_id: int) -> EquipmentRead:
        row = self._equipment.get(equipment_id)
        if row is None:
            raise NotFound("Equipment", equipment_id)
        return EquipmentRead.model_validate(row)

    def create_equipment(self, body: EquipmentCreate) -> EquipmentRead:
        row = self._save(lambda: self._equipment.create(body.model_dump(mode="json")))
        return EquipmentRead.model_validate(row)

    def update_equipment(self, equipment_id: int, body: EquipmentUpdate) -> EquipmentRead:
        changes = body.model_dump(exclude_unset=True, mode="json")
        row = self._save(lambda: self._equipment.update(equipment_id, changes)) if changes else self._equipment.get(equipment_id)
        if row is None:
            raise NotFound("Equipment", equipment_id)
        return EquipmentRead.model_validate(row)

    # ---------------------------------------------------------------- user accounts (SY-002)
    def list_users(self, filters: UserFilter) -> Page[UserRead]:
        rows, total = self._users.search(
            role=filters.role.value if filters.role else None,
            is_active=filters.is_active,
            limit=filters.limit,
            offset=filters.offset,
        )
        return Page[UserRead](
            items=[UserRead.model_validate(row) for row in rows], total=total, limit=filters.limit, offset=filters.offset
        )

    def get_user(self, user_id: int) -> UserRead:
        return UserRead.model_validate(self._user(user_id))

    def create_user(self, body: UserCreate) -> UserRead:
        """Hash the password (Argon2); the role/link CHECK in `app_user` backs up the request validation."""
        if self._users.username_taken(body.username):
            raise Conflict("username_taken", f"The username {body.username!r} is already in use.")
        for column in _LINKS:
            record_id = getattr(body, column)
            if record_id is None:
                continue
            if not self._users.record_exists(column, record_id):
                raise NotFound(column.removesuffix("_id").replace("_", " ").capitalize(), record_id)
            if self._users.linked_account(column, record_id) is not None:
                raise Conflict("account_exists", f"{column} {record_id} already has an account.")
        row = self._users.create(
            username=body.username,
            password_hash=hash_password(body.password.get_secret_value()),
            role=body.role.value,
            doctor_id=body.doctor_id,
            crew_member_id=body.crew_member_id,
            patient_id=body.patient_id,
        )
        self._session.commit()
        return UserRead.model_validate(row)

    def update_user(self, user_id: int, body: UserUpdate, principal: Principal) -> UserRead:
        """A password reset or a deactivation also ends the user's open sessions (their tokens stop working)."""
        self._user(user_id)
        if body.is_active is False and user_id == principal.user_id:
            raise Conflict("cannot_deactivate_self", "Administrators cannot deactivate their own account.")
        password_hash = hash_password(body.password.get_secret_value()) if body.password else None
        row = self._users.update(user_id, password_hash=password_hash, is_active=body.is_active)
        if password_hash is not None or body.is_active is False:
            self._users.revoke_all_sessions(user_id)
        self._session.commit()
        return UserRead.model_validate(row)

    def list_auth_logs(self, filters: AuthLogFilter) -> Page[AuthLogRead]:
        rows, total = self._users.search_auth_log(
            username=filters.username,
            event=filters.event.value if filters.event else None,
            at_from=filters.at_from,
            at_before=filters.at_before,
            limit=filters.limit,
            offset=filters.offset,
        )
        return Page[AuthLogRead](
            items=[AuthLogRead.model_validate(row) for row in rows],
            total=total,
            limit=filters.limit,
            offset=filters.offset,
        )

    def _user(self, user_id: int):  # noqa: ANN202 - a Row
        row = self._users.get(user_id)
        if row is None:
            raise NotFound("User", user_id)
        return row

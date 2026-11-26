"""Small summaries embedded in other responses, to avoid N+1 calls from the frontend."""

from pydantic import AwareDatetime

from app.schemas.common import ApiModel
from app.schemas.enums import AppointmentStatus, AreaType, CrewRole, Modality, PatrolCarStatus, Role


class DoctorBrief(ApiModel):
    doctor_id: int
    full_name: str
    specialty_code: str


class PatrolCarBrief(ApiModel):
    patrol_car_id: int
    plate_number: str
    status: PatrolCarStatus


class CrewBrief(ApiModel):
    crew_member_id: int
    full_name: str
    role: CrewRole


class AreaBrief(ApiModel):
    area_id: int
    area_name: str
    area_type: AreaType


class AppointmentBrief(ApiModel):
    appointment_id: int
    patient_id: int
    doctor_id: int
    patrol_car_id: int | None = None
    location_id: int
    modality: Modality
    scheduled_start: AwareDatetime
    scheduled_end: AwareDatetime
    status: AppointmentStatus


class UserBrief(ApiModel):
    user_id: int
    username: str
    role: Role

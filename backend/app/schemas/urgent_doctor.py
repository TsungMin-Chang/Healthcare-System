"""The urgent doctor for an emergency (GFR-013): candidates and the assignment."""

from pydantic import AwareDatetime, Field

from app.schemas.briefs import DoctorBrief
from app.schemas.common import ApiModel, ApiRequest, Id, QueryModel
from app.schemas.scheduling import AppointmentRead


class UrgentDoctorQuery(QueryModel):
    patrol_car_id: Id | None = Field(
        default=None, description="The car being sent. If a doctor rides in it now, that doctor is proposed first.")
    specialty_code: str | None = Field(default=None, description="Only doctors of this specialty.")
    duration_minutes: int = Field(default=30, ge=10, le=120, description="Length of the urgent visit.")


class UrgentDoctorCandidate(ApiModel):
    rank: int
    doctor: DoctorBrief
    rides_in_car: bool = Field(default=False, description="The doctor is already in the dispatched car (out on home visits).")
    free_now: bool = Field(description="No booking during the urgent visit.")
    bookings_to_move: list[int] = Field(description="Appointments that would be moved to other times (GFR-010).")


class UrgentDoctorCandidateList(ApiModel):
    alert_id: int
    patrol_car_id: int | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    candidates: list[UrgentDoctorCandidate]
    no_match_reason: str | None = None


class DoctorAssignmentCreate(ApiRequest):
    doctor_id: Id
    patrol_car_id: Id = Field(description="The patrol car sent to the patient; the doctor rides in it.")
    duration_minutes: int = Field(default=30, ge=10, le=120)


class MovedBooking(ApiModel):
    appointment_id: int = Field(description="The booking that was in the way; now `rescheduled` or `cancelled`.")
    replacement_appointment_id: int | None = Field(
        default=None, description="Its new appointment at the best alternative time (GFR-010), if one was found.")


class DoctorAssignmentRead(ApiModel):
    alert_id: int
    doctor: DoctorBrief
    patrol_car_id: int
    urgent_appointment: AppointmentRead
    moved_appointment_ids: list[int] = Field(description="Bookings moved out of the way; their patients were notified.")
    moved: list[MovedBooking]
    notifications_sent: int

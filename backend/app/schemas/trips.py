"""v3: patrol-car pickups to the hospital (PAT-003) and urgent doctor assignment (GFR-013)."""

import datetime as dt

from pydantic import AwareDatetime, Field

from app.schemas.briefs import DoctorBrief, PatrolCarBrief
from app.schemas.common import ApiModel, ApiRequest, Id, PageQuery, QueryModel
from app.schemas.enums import MobilityNeed, TripKind, TripStatus
from app.schemas.scheduling import AppointmentRead
from app.schemas.spatial import LocationRead


# ---------------------------------------------------------------- pickups (PAT-003)
class PickupProposalQuery(QueryModel):
    pickup_location_id: Id | None = Field(default=None, description="Default: the patient's current home.")
    mobility_need: MobilityNeed = MobilityNeed.none


class PickupProposal(ApiModel):
    appointment_id: int
    appointment_starts_at: AwareDatetime
    pickup_location: LocationRead
    destination_location: LocationRead
    mobility_need: MobilityNeed
    travel_minutes: float = Field(description="Road travel time from the pickup place to the hospital (SD-005).")
    planned_pickup_at: AwareDatetime = Field(description="Appointment start - travel time - 15-minute buffer.")
    planned_arrival_at: AwareDatetime
    patrol_car: PatrolCarBrief | None = Field(default=None, description="An eligible car, or none: the request waits.")
    message: str | None = None


class TripCreate(ApiRequest):
    appointment_id: Id
    pickup_location_id: Id | None = Field(default=None, description="Default: the patient's current home.")
    mobility_need: MobilityNeed = MobilityNeed.none
    notes: str | None = Field(default=None, max_length=2000)


class TripUpdate(ApiRequest):
    """Crew move a trip along (en_route, picked_up, arrived, no_show); patients may cancel;
    the administrator may also assign a car."""

    status: TripStatus | None = None
    patrol_car_id: Id | None = None
    notes: str | None = Field(default=None, max_length=2000)


class TripRead(ApiModel):
    trip_id: int
    kind: TripKind
    status: TripStatus
    patient_id: int
    appointment_id: int | None = None
    alert_id: int | None = None
    pickup_location: LocationRead
    destination_location: LocationRead
    mobility_need: MobilityNeed
    notes: str | None = None
    patrol_car: PatrolCarBrief | None = None
    planned_pickup_at: AwareDatetime | None = None
    planned_arrival_at: AwareDatetime | None = None
    picked_up_at: AwareDatetime | None = None
    arrived_at: AwareDatetime | None = None
    requested_by: int
    requested_at: AwareDatetime
    updated_at: AwareDatetime


class TripFilter(PageQuery):
    date: dt.date | None = Field(default=None, description="Planned pickup day (application time zone).")
    patient_id: Id | None = None
    patrol_car_id: Id | None = None
    status: TripStatus | None = None
    kind: TripKind | None = None


# ---------------------------------------------------------------- urgent doctor (GFR-013)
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

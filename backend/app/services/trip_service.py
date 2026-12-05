"""v3: patrol-car pickups to the hospital (PAT-003).

A patient (or the administrator) asks for a pickup for one of their booked hospital appointments.
The pickup time is the appointment start minus the road travel time (SD-005) minus a 15-minute
buffer. An eligible car (GFR-008) is assigned if there is one; otherwise the trip waits
(`requested`) for the administrator. The patient is notified (RT-011). One patient per trip,
one way only.
"""

from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import local_day_bounds, postgres_day_of_week
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.location_repository import LocationRepository
from app.repositories.postgres.patient_repository import PatientRepository
from app.repositories.postgres.routing_repository import RoutingRepository
from app.repositories.postgres.trip_repository import TripRepository
from app.schemas.briefs import PatrolCarBrief
from app.schemas.common import Page
from app.schemas.enums import Role, TripStatus
from app.schemas.spatial import LocationRead
from app.schemas.trips import PickupProposal, PickupProposalQuery, TripCreate, TripFilter, TripRead, TripUpdate
from app.services.booking_service import BookingService
from app.services.paging import to_page

BUFFER = timedelta(minutes=15)
FINAL = {TripStatus.arrived.value, TripStatus.cancelled.value, TripStatus.no_show.value}
CREW_STEPS = {TripStatus.en_route.value, TripStatus.picked_up.value, TripStatus.arrived.value, TripStatus.no_show.value}


def _location(row, prefix: str) -> LocationRead:
    return LocationRead(
        location_id=getattr(row, f"{prefix}_location_id"), address=getattr(row, f"{prefix}_address"),
        location_type=getattr(row, f"{prefix}_type"), geometry=getattr(row, f"{prefix}_geometry"),
        updated_at=getattr(row, f"{prefix}_updated_at"),
    )


def _trip_read(row) -> TripRead:
    return TripRead(
        trip_id=row.trip_id, kind=row.kind, status=row.status, patient_id=row.patient_id,
        appointment_id=row.appointment_id, alert_id=row.alert_id,
        pickup_location=_location(row, "pickup"), destination_location=_location(row, "destination"),
        mobility_need=row.mobility_need, notes=row.notes,
        patrol_car=PatrolCarBrief(patrol_car_id=row.patrol_car_id, plate_number=row.plate_number, status=row.car_status)
        if row.patrol_car_id else None,
        planned_pickup_at=row.planned_pickup_at, planned_arrival_at=row.planned_arrival_at,
        picked_up_at=row.picked_up_at, arrived_at=row.arrived_at, requested_by=row.requested_by,
        requested_at=row.requested_at, updated_at=row.updated_at,
    )


class TripService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._trips = TripRepository(session)
        self._appointments = AppointmentRepository(session)
        self._locations = LocationRepository(session)
        self._patients = PatientRepository(session)
        self._routing = RoutingRepository(session)

    # ------------------------------------------------------------ the proposal
    def propose(self, appointment_id: int, query: PickupProposalQuery, principal: Principal) -> PickupProposal:
        appointment = BookingService(self._session, self._settings).get_appointment(appointment_id, principal)
        if appointment.modality != "Hospital":
            raise ApiError(422, "pickup_only_for_hospital",
                           "A pickup can only be requested for a hospital appointment (not a home visit or a remote one).")
        if appointment.status not in ("requested", "confirmed"):
            raise Conflict("appointment_not_active", f"Appointment {appointment_id} is {appointment.status}.")

        if query.pickup_location_id is None:
            home = self._patients.primary_location(appointment.patient_id)
            if home is None:
                raise ApiError(422, "no_home_location", "The patient has no current home; give pickup_location_id.")
            pickup_id = home.location_id
        else:
            pickup_id = query.pickup_location_id
        pickup = self._locations.get(pickup_id)
        if pickup is None:
            raise NotFound("Location", pickup_id)
        hospital = appointment.location

        if not self._routing.has_road_network():
            raise ApiError(503, "no_road_network", "The road network is not loaded.")
        p_lon, p_lat = pickup.geometry["coordinates"][:2]
        h_lon, h_lat = hospital.geometry.coordinates[0], hospital.geometry.coordinates[1]
        path = self._routing.shortest_path(self._routing.nearest_vertex(p_lon, p_lat),
                                           self._routing.nearest_vertex(h_lon, h_lat), "time")
        if path is None:
            raise ApiError(409, "unreachable", "No road route connects the pickup place and the hospital.")
        travel = timedelta(seconds=float(path.seconds))
        pickup_at = appointment.scheduled_start - travel - BUFFER
        arrive_at = pickup_at + travel
        if arrive_at <= pickup_at:   # same place: keep a minimal trip so the times stay ordered
            arrive_at = pickup_at + timedelta(minutes=1)

        local = pickup_at.astimezone(self._settings.tz)
        cars = self._trips.eligible_cars(p_lon, p_lat, postgres_day_of_week(local), local.time().replace(tzinfo=None),
                                         pickup_at, arrive_at, query.mobility_need.value)
        car = cars[0] if cars else None
        return PickupProposal(
            appointment_id=appointment_id,
            appointment_starts_at=appointment.scheduled_start,
            pickup_location=LocationRead.model_validate(pickup),
            destination_location=hospital,
            mobility_need=query.mobility_need,
            travel_minutes=round(travel.total_seconds() / 60, 1),
            planned_pickup_at=pickup_at,
            planned_arrival_at=arrive_at,
            patrol_car=PatrolCarBrief(patrol_car_id=car.patrol_car_id, plate_number=car.plate_number, status=car.status)
            if car else None,
            message=None if car else "No eligible patrol car is free at that time; the request waits for the administrator.",
        )

    # ------------------------------------------------------------ trips
    def create(self, body: TripCreate, principal: Principal) -> TripRead:
        proposal = self.propose(
            body.appointment_id,
            PickupProposalQuery(pickup_location_id=body.pickup_location_id, mobility_need=body.mobility_need),
            principal,
        )
        appointment = self._appointments.get(body.appointment_id)
        car_id = proposal.patrol_car.patrol_car_id if proposal.patrol_car else None
        values = dict(
            kind="appointment_pickup", patient_id=appointment.patient_id, appointment_id=body.appointment_id,
            pickup_location_id=proposal.pickup_location.location_id,
            destination_location_id=proposal.destination_location.location_id,
            mobility_need=body.mobility_need.value, notes=body.notes, patrol_car_id=car_id,
            status=TripStatus.scheduled.value if car_id else TripStatus.requested.value,
            planned_pickup_at=proposal.planned_pickup_at, planned_arrival_at=proposal.planned_arrival_at,
            requested_by=principal.user_id,
        )
        with database_errors(self._session, overlap_code="car_busy"):
            trip_id = self._trips.insert(values)
            self._trips.notify(
                self._trips.user_of_patient(appointment.patient_id), "pickup",
                {"trip_id": trip_id, "status": values["status"], "planned_pickup_at": proposal.planned_pickup_at,
                 "patrol_car_id": car_id},
                body.appointment_id,
            )
            self._session.commit()
        return _trip_read(self._trips.get(trip_id))

    def _visible(self, row, principal: Principal) -> bool:
        if principal.role == Role.admin:
            return True
        if principal.role == Role.patient:
            return row.patient_id == principal.patient_id
        if principal.role == Role.crew and row.patrol_car_id and principal.crew_member_id and row.planned_pickup_at:
            from app.repositories.postgres.crew_repository import CrewRepository
            return CrewRepository(self._session).works_on_car(
                principal.crew_member_id, row.patrol_car_id, row.planned_pickup_at, row.planned_arrival_at)
        return False

    def get(self, trip_id: int, principal: Principal) -> TripRead:
        row = self._trips.get(trip_id)
        if row is None or not self._visible(row, principal):
            raise NotFound("Trip", trip_id)
        return _trip_read(row)

    def list_trips(self, filters: TripFilter, principal: Principal) -> Page[TripRead]:
        start = end = None
        if filters.date is not None:
            start, end = local_day_bounds(filters.date, self._settings.tz)
        patient_id = principal.patient_id if principal.role == Role.patient else filters.patient_id
        rows, total = self._trips.search(
            start, end, patient_id, filters.patrol_car_id,
            filters.status.value if filters.status else None, filters.kind.value if filters.kind else None,
            filters.limit, filters.offset,
        )
        if principal.role == Role.crew:
            rows = [r for r in rows if self._visible(r, principal)]
            total = len(rows)
        return to_page(rows, total, filters, TripRead, _trip_read)

    def update(self, trip_id: int, body: TripUpdate, principal: Principal) -> TripRead:
        row = self._trips.get(trip_id)
        if row is None or not self._visible(row, principal):
            raise NotFound("Trip", trip_id)
        changes = body.model_dump(exclude_unset=True, mode="json")
        status = changes.get("status")
        if row.status in FINAL and changes:
            raise Conflict("trip_closed", f"Trip {trip_id} is already {row.status}.")
        if principal.role == Role.patient and (set(changes) - {"status", "notes"} or status not in (None, "cancelled")):
            raise ApiError(403, "forbidden", "Patients can only cancel their pickup or change its notes.")
        if principal.role == Role.crew and (set(changes) - {"status", "notes"} or (status and status not in CREW_STEPS)):
            raise ApiError(403, "forbidden", "Crew can only move a trip along: en_route, picked_up, arrived or no_show.")
        if "patrol_car_id" in changes and "status" not in changes and row.status == TripStatus.requested.value:
            changes["status"] = TripStatus.scheduled.value   # the administrator assigned a waiting trip
        extra = {}
        if status == TripStatus.picked_up.value:
            extra["picked_up_at"] = "now()"
        if status == TripStatus.arrived.value:
            extra["arrived_at"] = "now()"
        if changes:
            with database_errors(self._session, overlap_code="car_busy"):
                self._trips.update(trip_id, changes, extra)
                if "patrol_car_id" in changes or status in ("cancelled", "scheduled"):
                    self._trips.notify(self._trips.user_of_patient(row.patient_id), "pickup",
                                       {"trip_id": trip_id, "status": changes.get("status", row.status),
                                        "patrol_car_id": changes.get("patrol_car_id", row.patrol_car_id)},
                                       row.appointment_id)
                self._session.commit()
        return _trip_read(self._trips.get(trip_id))

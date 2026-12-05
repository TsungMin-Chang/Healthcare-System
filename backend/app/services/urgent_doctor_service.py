"""v3: urgent doctor assignment (GFR-013).

For an urgent-doctor alert (RT-005) the system proposes on-duty doctors (right specialty, weekly
hours cover now, not unavailable). The administrator assigns one. Bookings of that doctor during
the urgent consultation are set to `rescheduled` and their patients are notified to choose a new
time (GFR-010 offers the alternatives). The urgent appointment is remote (triage level 1) with a
video link from the hospital system. The change is logged (SY-001).
"""

import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db_errors import database_errors
from app.core.errors import ApiError, Conflict, NotFound
from app.core.security import Principal
from app.core.timeutils import postgres_day_of_week
from app.repositories.postgres.appointment_repository import AppointmentRepository
from app.repositories.postgres.doctor_repository import DoctorRepository
from app.repositories.postgres.trip_repository import TripRepository
from app.schemas.briefs import DoctorBrief
from app.schemas.trips import (
    DoctorAssignmentCreate,
    DoctorAssignmentRead,
    UrgentDoctorCandidate,
    UrgentDoctorCandidateList,
    UrgentDoctorQuery,
)
from app.services.booking_service import VIDEO_BASE, BookingService


class UrgentDoctorService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._trips = TripRepository(session)   # alerts, notifications and the plan log live there
        self._doctors = DoctorRepository(session)
        self._appointments = AppointmentRepository(session)

    def _urgent_alert(self, alert_id: int):
        alert = self._trips.get_alert(alert_id)
        if alert is None:
            raise NotFound("Emergency alert", alert_id)
        if alert.alert_type != "urgent_doctor":
            raise ApiError(422, "not_urgent_doctor", f"Alert {alert_id} is a transport to the ER, not an urgent-doctor alert.")
        return alert

    def _candidates(self, specialty_code: str | None, minutes: int):
        start = self._trips.db_now()
        end = start + timedelta(minutes=minutes)
        local = start.astimezone(self._settings.tz)
        rows = self._trips.on_duty_doctors(postgres_day_of_week(local), local.time().replace(tzinfo=None),
                                           start, end, specialty_code)
        ranked = sorted(rows, key=lambda r: (len(r.bookings), r.doctor_id))   # free doctors first
        return start, end, ranked

    def candidates(self, alert_id: int, query: UrgentDoctorQuery) -> UrgentDoctorCandidateList:
        alert = self._urgent_alert(alert_id)
        self._session.rollback()   # release the row lock taken while reading the alert
        start, end, ranked = self._candidates(query.specialty_code, query.duration_minutes)
        reason = None
        if alert.status != "open":
            reason = f"Alert {alert_id} is already {alert.status}."
        elif not ranked:
            reason = "No doctor is on duty and available right now."
        return UrgentDoctorCandidateList(
            alert_id=alert_id, starts_at=start, ends_at=end,
            candidates=[
                UrgentDoctorCandidate(
                    rank=i, doctor=DoctorBrief(doctor_id=r.doctor_id, full_name=r.full_name, specialty_code=r.specialty_code),
                    free_now=not r.bookings, bookings_to_move=list(r.bookings),
                )
                for i, r in enumerate(ranked, 1)
            ],
            no_match_reason=reason,
        )

    def assign(self, alert_id: int, body: DoctorAssignmentCreate, principal: Principal) -> DoctorAssignmentRead:
        with database_errors(self._session, overlap_code="booking_conflict"):
            alert = self._urgent_alert(alert_id)   # locked until commit
            if alert.status != "open":
                raise Conflict("alert_not_open", f"Alert {alert_id} is already {alert.status}.")
            doctor = self._doctors.get(body.doctor_id)
            if doctor is None:
                raise NotFound("Doctor", body.doctor_id)
            start, end, ranked = self._candidates(None, body.duration_minutes)
            match = next((r for r in ranked if r.doctor_id == body.doctor_id), None)
            if match is None:
                raise Conflict("doctor_not_available", f"Doctor {body.doctor_id} is not on duty or is unavailable now.")

            moved = list(match.bookings)
            notified = 0
            for appointment_id in moved:   # free the doctor's time first, then book the urgent case
                self._appointments.update(appointment_id, {"status": "rescheduled"})
                booked = self._appointments.get(appointment_id)
                notified += self._trips.notify(
                    self._trips.user_of_patient(booked.patient_id), "reassignment",
                    {"appointment_id": appointment_id, "reason": "urgent_case",
                     "action": "Your doctor was called to an urgent case. Please choose a new time."},
                    appointment_id,
                )
            urgent_id = self._appointments.insert(dict(
                patient_id=alert.patient_id, doctor_id=body.doctor_id, patrol_car_id=None, location_id=alert.location_id,
                modality="Remote", scheduled_start=start, scheduled_end=end,
                video_link=VIDEO_BASE + secrets.token_hex(5), triage_level=1, status="confirmed",
            ))
            self._trips.assign_doctor(alert_id, body.doctor_id, urgent_id)
            notified += self._trips.notify(
                self._trips.user_of_doctor(body.doctor_id), "urgent_assignment",
                {"alert_id": alert_id, "appointment_id": urgent_id, "starts_at": start}, urgent_id,
            )
            self._trips.log_plan_change(
                "urgent_case", f"emergency_alert:{alert_id}",
                {"doctor_id": body.doctor_id, "appointments": moved},
                {"appointment_id": urgent_id, "doctor_id": body.doctor_id, "moved_to": "rescheduled"},
                principal.user_id,
            )
            self._session.commit()
        appointment = BookingService(self._session, self._settings).get_appointment(urgent_id, principal)
        return DoctorAssignmentRead(
            alert_id=alert_id,
            doctor=DoctorBrief(doctor_id=doctor.doctor_id, full_name=doctor.full_name, specialty_code=doctor.specialty_code),
            urgent_appointment=appointment, moved_appointment_ids=moved, notifications_sent=notified,
        )

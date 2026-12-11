"""Enumerations shared by request/response models.

Every value set mirrors a CHECK constraint in `design/schema_tables.sql`, so the API
rejects (422) anything the database would reject. Keep them in sync with `design/model.py`.
"""

from enum import IntEnum, StrEnum


class Role(StrEnum):  # app_user.role
    patient = "patient"
    doctor = "doctor"
    crew = "crew"
    admin = "admin"
    custodian = "custodian"


class AuthEvent(StrEnum):  # auth_log.event
    login = "login"
    logout = "logout"
    login_failed = "login_failed"


class Modality(StrEnum):  # appointment / care_request / diagnosis .modality: the service (FR v3)
    hospital = "Hospital"  # at the hospital, no patrol car
    home_visit = "HomeVisit"  # the doctor rides in the patrol car; an emergency is an urgent home visit
    remote = "Remote"  # video call; the appointment carries the hospital system's video_link


class AreaType(StrEnum):
    patrol = "patrol"
    practice = "practice"


class LocationType(StrEnum):
    home = "home"
    clinic = "clinic"
    depot = "depot"
    emergency = "emergency"
    other = "other"


class PatrolCarStatus(StrEnum):
    idle = "idle"
    en_route = "en_route"
    on_visit = "on_visit"
    unavailable = "unavailable"


class CrewRole(StrEnum):
    driver = "driver"
    paramedic = "paramedic"
    nurse = "nurse"


class CrewStatus(StrEnum):
    active = "active"
    inactive = "inactive"


class CoverageType(StrEnum):  # patrol_schedule.coverage_type
    routine = "routine"
    emergency = "emergency"


class SlotType(StrEnum):  # doctor_availability / doctor_slot .slot_type
    regular = "regular"
    emergency = "emergency"


class EquipmentStatus(StrEnum):  # car_equipment.status
    ok = "ok"
    expired = "expired"
    broken = "broken"


class CareRequestStatus(StrEnum):
    open = "open"
    booked = "booked"
    cancelled = "cancelled"


class AppointmentStatus(StrEnum):
    requested = "requested"
    confirmed = "confirmed"
    done = "done"
    cancelled = "cancelled"
    rescheduled = "rescheduled"


class UrgencyLevel(IntEnum):  # emergency_alert.urgency_level, appointment.triage_level (RT-005)
    critical = 1
    urgent = 2
    normal = 3


class AlertStatus(StrEnum):
    open = "open"
    dispatched = "dispatched"
    resolved = "resolved"
    cancelled = "cancelled"


class DispatchStatus(StrEnum):
    proposed = "proposed"
    confirmed = "confirmed"
    rejected = "rejected"
    acknowledged = "acknowledged"
    completed = "completed"


class NotificationKind(StrEnum):
    eta_change = "eta_change"
    doctor_unavailable = "doctor_unavailable"
    dispatch = "dispatch"
    reassignment = "reassignment"
    other = "other"


class NotificationResponse(StrEnum):
    accepted = "accepted"
    rejected = "rejected"
    cancelled = "cancelled"


class PlanTrigger(StrEnum):  # plan_change_log.trigger_type
    traffic = "traffic"
    alert = "alert"
    doctor_unavailable = "doctor_unavailable"
    car_unavailable = "car_unavailable"
    manual = "manual"


class RouteReason(StrEnum):
    planned = "planned"
    traffic = "traffic"
    emergency = "emergency"
    reassignment = "reassignment"


class TrafficEventType(StrEnum):
    accident = "accident"
    roadblock = "roadblock"
    construction = "construction"
    congestion = "congestion"
    other = "other"


class TrafficSource(StrEnum):
    manual = "manual"
    tdx = "tdx"
    simulated = "simulated"


class ResourceType(StrEnum):  # which FK of resource_unavailability is set
    doctor = "doctor"
    patrol_car = "patrol_car"
    crew_member = "crew_member"


class ConsentType(StrEnum):
    diagnosis = "diagnosis"
    recording = "recording"
    sharing = "sharing"


class ConsentRelationship(StrEnum):
    self_ = "self"
    guardian = "guardian"
    agent = "agent"


class ConsentMethod(StrEnum):
    e_signature = "e_signature"
    checkbox = "checkbox"
    verbal_recorded = "verbal_recorded"
    paper_scanned = "paper_scanned"


class DiagnosisStatus(StrEnum):
    current = "current"
    past = "past"


class SignatureType(StrEnum):
    doctor = "doctor"
    institutional = "institutional"


class EvidenceFileType(StrEnum):
    video = "video"
    image = "image"


class IntegrityStatus(StrEnum):
    ok = "ok"
    mismatch = "mismatch"
    missing = "missing"


class AccessAction(StrEnum):  # access_log.action (RD-009)
    view = "view"
    edit = "edit"
    upload = "upload"
    download = "download"
    copy = "copy"
    delete = "delete"


class AccessOutcome(StrEnum):
    allowed = "allowed"
    denied = "denied"


class DestructionStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    done = "done"


class RecordType(StrEnum):  # destruction_log.record_type
    diagnosis = "diagnosis"
    evidence = "evidence"


class RetentionRecordKind(StrEnum):  # retention_rule.record_kind (DM-012)
    diagnosis = "diagnosis"
    image = "image"
    video = "video"


class BackupStatus(StrEnum):
    running = "running"
    ok = "ok"
    failed = "failed"


class SyncStatus(StrEnum):  # graph_sync_outbox.status (GFR-004)
    pending = "pending"
    done = "done"
    failed = "failed"


class SyncOp(StrEnum):
    upsert = "upsert"
    delete = "delete"


class GraphEntityType(StrEnum):  # GFR-012 starting points
    patient = "patient"
    appointment = "appointment"
    patrol_car = "patrol_car"

// Friendly names for the types generated from the team's API contract (docs/openapi.json).
// Regenerate api-types.ts with:  npx openapi-typescript ../docs/openapi.json -o src/lib/api-types.ts
import type { components } from "./api-types";

type S = components["schemas"];

export type Role = S["Role"];
export type UserRead = S["UserRead"];
export type UserCreate = S["UserCreate"];
export type DoctorCreate = S["DoctorCreate"];
export type CrewMemberCreate = S["CrewMemberCreate"];
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export type Point = S["Point"];
export type MultiPolygon = S["MultiPolygon"];
export type LineString = S["LineString"];

export type AreaRead = S["AreaRead"];
export type LocationRead = S["LocationRead"];
export type PatientRead = S["PatientRead"];
export type DoctorRead = S["DoctorRead"];
export type PatrolCarStatus = S["PatrolCarStatus"];
export type PatrolCarPositionCollection = S["PatrolCarPositionCollection"];
export type PatrolCarPositionFeature = S["PatrolCarPositionFeature"];
export type RouteRead = S["RouteRead"];
export type RouteSummary = S["RouteSummary"];
export type CoverageResult = S["CoverageResult"];
export type CoverageGapReport = S["CoverageGapReport"];

export type CareRequestCreate = S["CareRequestCreate"];
export type CareRequestRead = S["CareRequestRead"];
// Time windows (team update 20 Dec, backend branch time-windows): fields added by hand until
// docs/openapi.json is regenerated. All optional, so the current backend still type-checks.
export type TimeWindow = "morning" | "afternoon";
type DoctorBriefTW = S["DoctorBrief"] & { specialty_name?: string | null };
export type BookingOption = Omit<S["BookingOption"], "doctor" | "slot"> & { doctor: DoctorBriefTW; slot: SlotRead };
export type BookingOptionList = Omit<S["BookingOptionList"], "options"> & { options: BookingOption[] };
export type AppointmentCreate = S["AppointmentCreate"];
export type AppointmentRead = Omit<S["AppointmentRead"], "doctor"> & {
  doctor: DoctorBriefTW;
  time_window?: TimeWindow | null;   // the booked window; null only for an urgent visit
  queue_number?: number | null;      // place in the doctor's window queue; null = home visit not routed yet, or cancelled
  now_serving?: number | null;       // lowest number still waiting in the same doctor's window
  eta?: string | null;               // home visits: planned arrival on the car's active route
  has_diagnosis?: boolean;           // a medical record exists for this visit
};
export type AppointmentUpdate = S["AppointmentUpdate"];
export type GraphNeighborhood = S["GraphNeighborhood"];
export type GraphEntityType = S["GraphEntityType"];

export type DiagnosisTimeline = S["DiagnosisTimeline"];
export type DiagnosisTimelineEntry = S["DiagnosisTimelineEntry"];
export type DiagnosisCreate = S["DiagnosisCreate"];
export type DiagnosisRead = S["DiagnosisRead"];
export type EvidenceFileWithViewers = S["EvidenceFileWithViewers"];
export type ExpiringRecord = S["ExpiringRecord"];
export type DestructionRequestRead = S["DestructionRequestRead"];
export type UrgencyLevel = S["UrgencyLevel"];
export type TrafficImpactCollection = S["TrafficImpactCollection"];
export type TrafficFeedStatus = S["TrafficFeedStatus"];
export type StatusChangeRead = S["StatusChangeRead"];
export type SignatureRead = S["SignatureRead"];
export type AccessLogRead = S["AccessLogRead"];
export type IntegrityCheckRead = S["IntegrityCheckRead"];
export type Modality = S["Modality"];
export type DiagnosisStatus = S["DiagnosisStatus"];
export type ConsentStatus = S["ConsentStatus"];
export type ConsentType = S["ConsentType"];
export type ConsentCreate = S["ConsentCreate"];
export type ConsentRead = S["ConsentRead"];
export type EvidenceFileRead = S["EvidenceFileRead"];
export type EvidenceFileType = S["EvidenceFileType"];
export type MedicationIn = S["MedicationIn"];
export type DestructionLogRead = S["DestructionLogRead"];
export type PatientCreate = S["PatientCreate"];
export type LocationCreate = S["LocationCreate"];
export type PrivacyNoticeRead = S["PrivacyNoticeRead"];
export type NoticeAckRead = S["NoticeAckRead"];
export type CrewAppointmentRead = S["CrewAppointmentRead"];
export type CrewAssignmentRead = S["CrewAssignmentRead"];
export type CrewMemberRead = S["CrewMemberRead"];
export type PatrolCarRead = S["PatrolCarRead"];
export type SyncStatusSummary = S["SyncStatusSummary"];
export type SyncEventRead = S["SyncEventRead"];
export type ReconciliationReport = S["ReconciliationReport"];
export type BackupRead = S["BackupRead"];
export type TravelEstimate = S["TravelEstimate"];

// Real-time: emergencies, dispatch, unavailability, reassignment, notifications (RT-005..RT-013, GFR-013, SY-001)
export type AlertStatus = S["AlertStatus"];
export type CallerRelationship = S["CallerRelationship"];
export type EmergencyAlertRead = S["EmergencyAlertRead"];
export type EmergencyAlertCreate = S["EmergencyAlertCreate"];
export type DispatchRead = S["DispatchRead"];
export type DispatchUpdateRead = S["DispatchUpdateRead"];
export type DelayedAppointment = S["DelayedAppointment"];
export type CrewDispatchRead = S["CrewDispatchRead"];
export type UrgentDoctorCandidateList = S["UrgentDoctorCandidateList"];
export type DoctorAssignmentCreate = S["DoctorAssignmentCreate"];
export type DoctorAssignmentRead = S["DoctorAssignmentRead"];
export type ResourceType = S["ResourceType"];
export type ResourceUnavailabilityCreate = S["ResourceUnavailabilityCreate"];
export type ResourceUnavailabilityRead = S["ResourceUnavailabilityRead"];
export type ResourceUnavailabilityCreated = S["ResourceUnavailabilityCreated"];
export type AppointmentBrief = S["AppointmentBrief"];
export type ReassignmentProposal = S["ReassignmentProposal"];
export type ReassignmentRead = S["ReassignmentRead"];
export type NotificationRead = S["NotificationRead"];
export type NotificationUpdate = S["NotificationUpdate"];
export type NotificationResponse = S["NotificationResponse"];
export type PlanChangeRead = S["PlanChangeRead"];
export type SlotRead = S["SlotRead"] & { time_window?: TimeWindow | null; capacity?: number | null; booked?: number | null };

// Setup forms, patient details, unsigned records, road reports (ADM-002, SD-001, PAT-001, DM-005, RT-002)
export type PatientUpdate = S["PatientUpdate"];
export type PatientLocationCreate = S["PatientLocationCreate"];
export type PatientLocationRead = S["PatientLocationRead"];
export type DoctorAvailabilityCreate = S["DoctorAvailabilityCreate"];
export type DoctorAvailabilityRead = S["DoctorAvailabilityRead"];
export type PatrolCarCreate = S["PatrolCarCreate"];
export type PatrolScheduleCreate = S["PatrolScheduleCreate"];
export type PatrolScheduleRead = S["PatrolScheduleRead"];
export type EquipmentRead = S["EquipmentRead"];
export type CarEquipmentCreate = S["CarEquipmentCreate"];
export type CarEquipmentRead = S["CarEquipmentRead"];
export type CrewAssignmentCreate = S["CrewAssignmentCreate"];
export type UnsignedDiagnosis = S["UnsignedDiagnosis"];
export type TrafficEventCreate = S["TrafficEventCreate"];
export type TrafficEventRead = S["TrafficEventRead"];
export type TrafficEventType = S["TrafficEventType"];
export type PlanTrigger = S["PlanTrigger"];

// Friendly names for the types generated from the team's API contract (docs/openapi.json).
// Regenerate api-types.ts with:  npx openapi-typescript ../docs/openapi.json -o src/lib/api-types.ts
import type { components } from "./api-types";

type S = components["schemas"];

export type Role = S["Role"];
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
export type BookingOptionList = S["BookingOptionList"];
export type BookingOption = S["BookingOption"];
export type AppointmentCreate = S["AppointmentCreate"];
export type AppointmentRead = S["AppointmentRead"];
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

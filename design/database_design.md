# Database design v2: PostgreSQL/PostGIS + Neo4j

This design implements [`docs/functional_requirements_v4.md`](../docs/functional_requirements_v4.md) (FR v4, final, 2026-12-13; v3 from 2026-12-08, v2 before). All files are generated from `model.py`. To change the model:

1. Edit `model.py`.
2. In `design/`, run `python model.py .`.
3. Write a migration in `db/migrations` that makes the same change for the online database (e.g.
   `v2_video_link_evidence_retention.sql`) and apply it once (see the README). The throwaway test database
   loads `schema_tables.sql` on every start.

| File | What it is |
| --- | --- |
| `schema_tables.sql` | PostgreSQL DDL: 45 tables, indexes, the graph sync outbox trigger, the retention and deletion triggers, and the logged read functions and access-log triggers (RD-009). It is loaded into an empty database; the Compose `test-db` service does so on every start (checked on PostgreSQL 16.9, PostGIS 3.5.2, pgRouting 3.8.0). |
| `graph_schema.cypher` | Neo4j constraints, the node and relationship catalogue, and sketches of the main queries. Apply it once to Neo4j Aura (15 uniqueness constraints, 2 indexes, all `IF NOT EXISTS`). |
| `er_diagram.dot`, `graph_model.dot`, `cross_db_mapping.md` | Also written by `model.py`, but not committed. They hold the ER diagram (tables with a thick green border are projected to Neo4j), the Neo4j graph model, and the shared-ID table in section 2. Render the diagrams with Graphviz, e.g. `dot -Tsvg er_diagram.dot -o er_diagram.svg`. |

The committed `schema_tables.sql` and `graph_schema.cypher` match what `model.py` generates (checked 2026-12-15).

## 1. Which database holds what

**PostgreSQL (with PostGIS and pgRouting) is the system of record for everything.** Every write goes there first.

**Neo4j is a read-only projection.** It holds only what the relationship and scheduling queries need.

| Kind of data | PostgreSQL | Neo4j | Why |
| --- | --- | --- | --- |
| Entities: patients, doctors, clinics, cars, crew, equipment, areas, locations | Full rows | Node with its ID and a few properties | The graph needs the entities to traverse; the full details stay relational. |
| Geometry: areas, points, routes, traffic events | `geometry` columns with GiST indexes | Not stored (a point is kept for display only) | PostGIS does spatial queries; Neo4j gets their results as relationships (`IN_AREA`, `AFFECTS`). |
| Road network and routing | `ways` (osm2pgrouting), pgRouting, `live_edge_speed`, `tdx_section_map` | None | Routing is pgRouting's job (SD-003, SD-005, RT-001). |
| Scheduling: slots, appointments, patrol schedules, shifts, equipment, unavailability | Full rows; EXCLUDE constraints prevent double booking | Nodes and relationships | GFR-007 to GFR-010 traverse these to list options and alternatives. |
| Real-time: alerts, dispatch proposals, routes | Full rows | Alert and Route nodes, `DISPATCHED`, `STOP` | Lets the graph view show the current situation. |
| Clinical data: diagnosis, medication, evidence, consent | Full rows | **Only** `(:Doctor)-[:TREATED {first_at, last_at, count}]->(:Patient)` | Clinical reads must be logged (RD-009). A copy in Neo4j would bypass the log, so the graph holds no clinical content. |
| Compliance and logs: access, destruction, backup, auth, retention, privacy notice, plan changes | Append-only tables | None | These are audit records, not relationships. |
| Patient name, phone, national ID | Yes | **No** | Data minimisation (PDPA). Graph views show record IDs (GFR-012). |

## 2. Cross-database links (shared IDs)

**Rule:** every Neo4j node stores its PostgreSQL primary key under the same property name, for example `(:Patient {patient_id: 42})` ↔ `patient.patient_id = 42`.

- Each key has a Neo4j uniqueness constraint (`graph_schema.cypher`), as GFR-003 requires.
- IDs are always generated in PostgreSQL (`SERIAL`). Neo4j never creates IDs.
- Relationships that come from their own table (for example `COVERS` from `patrol_schedule`) also carry that table's ID, so each one can be updated or deleted individually.
- The link IDs most often used between the two systems are `patient_id`, `doctor_id`, `patrol_car_id`, `area_id`, `location_id`, `appointment_id` and `slot_id`.

| PostgreSQL source | Shared ID (PG primary key = Neo4j key property) | In Neo4j as |
| --- | --- | --- |
| `patient` | `patient_id` | node `:Patient` |
| `doctor` | `doctor_id` | node `:Doctor` |
| `specialty` | `specialty_code` | node `:Specialty` |
| `clinic` | `clinic_id` | node `:Clinic` |
| `area` | `area_id` | node `:Area` |
| `location` | `location_id` | node `:Location` |
| `patrol_car` | `patrol_car_id` | node `:PatrolCar` |
| `crew_member` | `crew_member_id` | node `:CrewMember` |
| `equipment` | `equipment_id` | node `:Equipment` |
| `doctor_slot` | `slot_id` | node `:TimeSlot` |
| `resource_unavailability` | `unavailability_id` | node `:Unavailability` |
| `appointment` | `appointment_id` | node `:Appointment` |
| `emergency_alert` | `alert_id` | node `:EmergencyAlert` |
| `route` | `route_id` | node `:Route` |
| `traffic_event` | `traffic_event_id` | node `:TrafficEvent` |
| `patient_location` | `patient_location_id` | `(:Patient)-[:LIVES_AT]->(:Location)` |
| `PostGIS: ST_Covers(area.geom, location.geom)` | endpoint ids | `(:Location)-[:IN_AREA]->(:Area)` |
| `clinic.location_id` | endpoint ids | `(:Clinic)-[:AT]->(:Location)` |
| `doctor.clinic_id` | endpoint ids | `(:Doctor)-[:WORKS_AT]->(:Clinic)` |
| `doctor.specialty_code` | endpoint ids | `(:Doctor)-[:HAS_SPECIALTY]->(:Specialty)` |
| `doctor.practice_area_id` | endpoint ids | `(:Doctor)-[:PRACTICES_IN]->(:Area)` |
| `doctor_slot.doctor_id` | endpoint ids | `(:Doctor)-[:HAS_SLOT]->(:TimeSlot)` |
| `diagnosis (aggregated: ids and dates only)` | endpoint ids | `(:Doctor)-[:TREATED]->(:Patient)` |
| `resource_unavailability.doctor_id` | endpoint ids | `(:Doctor)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `resource_unavailability.patrol_car_id` | endpoint ids | `(:PatrolCar)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `resource_unavailability.crew_member_id` | endpoint ids | `(:CrewMember)-[:HAS_UNAVAILABILITY]->(:Unavailability)` |
| `patrol_car.depot_location_id` | endpoint ids | `(:PatrolCar)-[:BASED_AT]->(:Location)` |
| `patrol_schedule` | `patrol_schedule_id` | `(:PatrolCar)-[:COVERS]->(:Area)` |
| `car_crew_assignment` | `assignment_id` | `(:PatrolCar)-[:STAFFED_BY]->(:CrewMember)` |
| `car_equipment` | `car_equipment_id` | `(:PatrolCar)-[:CARRIES]->(:Equipment)` |
| `appointment.patient_id` | endpoint ids | `(:Appointment)-[:FOR]->(:Patient)` |
| `appointment.doctor_id` | endpoint ids | `(:Appointment)-[:WITH]->(:Doctor)` |
| `appointment.slot_id` | endpoint ids | `(:Appointment)-[:USES]->(:TimeSlot)` |
| `appointment.patrol_car_id` | endpoint ids | `(:Appointment)-[:SERVED_BY]->(:PatrolCar)` |
| `appointment.location_id` | endpoint ids | `(:Appointment)-[:AT]->(:Location)` |
| `emergency_alert.patient_id` | endpoint ids | `(:EmergencyAlert)-[:FOR]->(:Patient)` |
| `emergency_alert.location_id` | endpoint ids | `(:EmergencyAlert)-[:AT]->(:Location)` |
| `dispatch` | `dispatch_id` | `(:EmergencyAlert)-[:DISPATCHED]->(:PatrolCar)` |
| `route.patrol_car_id` | endpoint ids | `(:Route)-[:DRIVEN_BY]->(:PatrolCar)` |
| `route_stop` | `route_stop_id` | `(:Route)-[:STOP]->(:Appointment)` |
| `route_stop` | `route_stop_id` | `(:Route)-[:STOP]->(:EmergencyAlert)` |
| `PostGIS: ST_Intersects(traffic_event.geom, route.geom)` | endpoint ids | `(:TrafficEvent)-[:AFFECTS]->(:Route)` |

## 3. How they stay in sync

1. **Outbox in the same transaction (GFR-004).** Every projected table has an `AFTER INSERT/UPDATE/DELETE` trigger. It writes `(entity, entity_id, op)` to `graph_sync_outbox` inside the same transaction as the change. A rolled-back change leaves no outbox row, and a committed change always leaves one.
2. **Sync worker.** A small Python job reads pending outbox rows in `event_id` order. For each row it re-reads the current PostgreSQL row by ID and applies it to Neo4j with `MERGE` on the key property. The worker always uses the latest state, so replaying a row is harmless (idempotent). It then marks the row `done`.
3. **Spatial relationships are computed in PostGIS during sync:**
   - When a `location` or `area` changes, the worker runs `ST_Covers(area.geom, location.geom)` and rewrites the `IN_AREA` edges of the affected nodes.
   - When a `traffic_event` or `route` changes, it runs `ST_Intersects` and rewrites `AFFECTS`.
4. **`TREATED` is recalculated** from `diagnosis` (IDs and dates only) whenever a diagnosis is inserted or deleted. Open issue: a delete event carries only `diagnosis_id`, so the worker can't tell which (doctor, patient) pair to recompute (section 5).
5. **Failures (GFR-005).** Failed rows stay `failed` with `attempts` and `last_error`, and are retried with backoff. While a failed row exists for an entity, graph answers about that entity carry a "may be stale" flag.
6. **Reconciliation (GFR-006).** An admin job compares the ID sets of each label in PostgreSQL and Neo4j, reports missing, extra or duplicate items, and re-queues them. The same job can rebuild the whole graph from scratch, because Neo4j holds nothing that isn't in PostgreSQL.
7. **Booking (GFR-011).** Bookings always go to PostgreSQL. The appointment EXCLUDE constraints reject a double booking even if the graph was briefly out of date. The new appointment then reaches Neo4j through the outbox.

**Where this lives in the backend:**

| Part | Location |
| --- | --- |
| Sync worker | `backend/app/workers/outbox_sync.py`, the only code that writes to Neo4j (through `repositories/graph/projection_repository.py`). Its `PROJECTION` table maps each outbox entity to its label or relationship. |
| API reads of Neo4j | Run in READ-mode sessions (`core/graph.read_session`), so Neo4j rejects a write from the API side. |
| Clinical reads and the access log | The API's role (`db/init/30_app_role.sql`) cannot SELECT clinical content; it calls the logged functions `read_diagnoses`, `read_evidence_files`, `open_evidence_file`, `read_status_changes`. Request context comes from `core/database.set_audit_context`; row rules from `services/clinical_access.py`. |
| Sync status and reconciliation | `GET /api/graph/sync-status`, `GET /api/graph/sync-events`, `POST /api/graph/sync-events/{id}/retries`, `POST /api/graph/reconciliations`. |
| Login sessions (SY-002) | `core/security.get_current_principal` accepts a token only while its `auth_session` row is open and the user is active; `services/auth_service.py` writes `auth_session` and `auth_log`. |
| Plan change log (SY-001) | `services/plan_change_service.PlanChangeLog.record`, called in the transaction that changes the plan. |

## 4. Main changes

**New tables:**

| Area | Tables |
| --- | --- |
| Scheduling | `specialty`, `doctor_slot`, `resource_unavailability`, `care_request`, `dispatch` |
| Real-time | `notification`, `plan_change_log`, `tdx_section_map`, `live_edge_speed` |
| Clinical | `diagnosis_medication` |
| Compliance | `processing_purpose`, `privacy_notice`, `notice_ack`, `retention_rule`, `destruction_request`, `destruction_log` |
| System | `auth_log`, `auth_session` (added 2026-12-04, SY-002), `backup_log`, `graph_sync_outbox` |

**Fixes:**
- **Duplicate `updated_at`:** removed. `diagnosis_update` now uses `changed_at`, and append-only logs get no `updated_at`.
- **`diagnosis`:**
  - New columns: symptoms, an ICD-10 format check, `record_hash`, `signature_type`, `signed_at`, `is_human_trial`.
  - `retention_until` can be NULL for human-trial records only, and a trigger fills it in from `retention_rule` (7 years, or age 18 + 7, whichever is later). The default rules are seeded by `db/init/20_reference_data.sql`.
- **`evidence_file`:**
  - Can belong to an appointment, which covers patient uploads before a diagnosis exists.
  - New columns: `uploaded_by`, `integrity_status`, `last_verified_at`.
  - `encryption_key_id` is now required.
- **`access_log`:**
  - New columns: `outcome` (allowed/denied) and `purpose_code`.
  - New action: `upload`.
  - It references records by plain ID, with no foreign key, so log rows outlive destroyed records.
- **Deleting records:** a trigger blocks deleting a diagnosis or evidence file before its retention date. An evidence file's date comes from the `image`/`video` rule (`evidence_retention` trigger).
- **Access log (RD-001, RD-005, RD-009), added 2026-12-02:**
  - Logged read functions return diagnoses (with medication), evidence metadata, storage locations and status history, and write one `access_log` row per record returned. They need `app.user_id` to be set.
  - Triggers log inserts, edits and deletes of `diagnosis` and `evidence_file`, and write `diagnosis_update` on every status change, with the note from `app.status_note`.
  - Medications are changed only through `set_diagnosis_medications`, which refuses signed records.
  - Within one transaction, a user's repeat of the same action on the same record is logged once.
  - `has_consent(patient, appointment, type)` returns the active consent covering a scope (DM-007).
- **Consent:** new column `proof` (the signature, the acknowledged text, or a reference to the recording or scan, RD-006).
- **FR v4 services (migrations `db/migrations/v2_hospital_modality.sql` and `v2_video_link_evidence_retention.sql`):**
  - `care_request`, `appointment` and `diagnosis`: `modality` is `Hospital`, `Offline` (home care visit) or `Remote`. FR v4 keeps `Offline`; the FR v3 rename to `HomeVisit` was dropped.
  - `appointment.video_link`: the hospital system's video-call link. Two CHECKs allow it only on `Remote` appointments and only as an `https://` link (PAT-002, GFR-011, RD-002).
  - `evidence_file.retention_until` is set by the `evidence_retention` trigger (image/video rule, counted from `stored_at`), and destroying a diagnosis removes its evidence rows (`ON DELETE CASCADE`, DM-004).
  - `read_diagnoses` returns diagnoses in plain time order (RD-001).
- **Constraints and checks:**
  - EXCLUDE constraints stop double-booking a doctor or a car, and putting one crew member on two cars at the same time.
  - New role `custodian`, and a CHECK that a user's role matches its linked doctor, crew member or patient.
  - Car status is now idle/en_route/on_visit/unavailable, and urgency levels run 1–3.
- **Routes:** a route can supersede an earlier one (versioning), and each car can have only one active route per day. Route stops gained `delay_minutes` and `reachable`.
- **Consent:** linked to a processing purpose, with a fixed set of methods. It can be a standing consent, not tied to one appointment.

## 5. Open points for the team

- **Patient name:** the graph shows patients by ID only. If the demo needs names in Neo4j Browser, add `full_name` to `:Patient` and note the trade-off in the report.
- **Time slots:** `doctor_slot` is generated for the next 14 days from `doctor_availability` by the scheduler's `slot_generation` job (daily at 01:00; still a placeholder), for example using `generate_series` in 30-minute steps. Slot length is a team choice.
- **Alternative to Neo4j:** Apache AGE would put the graph inside PostgreSQL and remove the sync step. The spec allows either, but the design above assumes Neo4j, as recommended.

### Schema gaps (found 2026-11-27 when loading the schema)

Items 1–6 were reproduced against the running database, in a transaction that was rolled back.
Items marked **Fixed** are covered by tests in `backend/tests/test_remote_diagnosis.py` and
`backend/tests/test_system.py`.

1. **Fixed 2026-12-02: diagnoses couldn't be inserted.** `retention_rule` started empty, so the `diagnosis_retention` trigger set `retention_until = NULL` and the CHECK `is_human_trial OR retention_until IS NOT NULL` failed. `db/init/20_reference_data.sql` now seeds the default rules (Medical Care Act Art. 70: 7 years, or age 18 + 7) for `diagnosis`, `image` and `video`. Tested on a fresh volume: an adult's diagnosis gets +7 years, a minor's gets birth + 25 years, a human-trial record gets NULL, the date is recomputed when `diagnosed_at` changes, and an early delete is blocked. (DM-001)
2. **Fixed 2026-12-02: evidence retention was never set.** The `evidence_retention` trigger now sets `evidence_file.retention_until` from the `image`/`video` rule, counted from `stored_at`, with the patient taken from the diagnosis or the appointment. Evidence of a human-trial diagnosis has no end date. (DM-001, DM-012)
3. **Destroying a diagnosis is blocked by its evidence.** `evidence_file.diagnosis_id` has no `ON DELETE` action, so deleting an expired diagnosis fails while evidence rows exist. Either define the deletion order (evidence first) or change the FK. (DM-004)
4. **The outbox loses the keys `TREATED` needs on delete.** A `diagnosis` delete enqueues only `diagnosis_id`. Once the row is gone, the worker can't tell which (doctor, patient) `TREATED` edge to recompute. Add the old FK IDs (or a payload) to `graph_sync_outbox` for deletes. (GFR-004)
5. **Fixed 2026-12-02 for the API: append-only logs weren't enforced.** The application role has no INSERT, UPDATE or DELETE on `access_log` (rows come only from the logging functions and triggers), and no UPDATE or DELETE on `auth_log`, `destruction_log`, `plan_change_log`, `backup_log` and `notice_ack`. The owner account used by the workers can still change them. (RD-009)
6. **Fixed 2026-12-02 for the API, open again online: the backend connected as a superuser.** The application role `healthcare_app` (`db/init/30_app_role.sql`) has no SELECT on clinical content and reads it through the logged `SECURITY DEFINER` functions; the tests connect as it. Since 2026-12-11 the backend uses the online Supabase database as the user in `POSTGRES_URI` (`postgres`), because the role doesn't exist there yet. The outbox worker, the scheduler and the seed use the owner account.
7. **Partly fixed: database objects named in the requirements.** Added 2026-12-02: `has_consent(patient, appointment, type)` (DM-007), the logged read functions (RD-001), the `diagnosis_update` status trigger (RD-005). Still missing: `cars_covering(location_id, ts)` (SD-002) and the views for DM-002, DM-005 and ADM-001.
8. **Fixed 2026-12-02: `consent` couldn't store the signature or checkbox acknowledgement.** New column `consent.proof`. (RD-006)
9. **`patrol_schedule` has no effective date range,** although SD-001 says "effective time intervals". Nothing stops one car being scheduled in two areas at overlapping times.
10. **Fixed 2026-12-04: logout couldn't revoke a JWT before it expired.** New table `auth_session`, one row per issued token (the JWT `jti`). A token is accepted only while its session is not revoked or expired and the user is active, so logout, a password reset or a deactivation ends it at once. Indexes `auth_log (username, at)` (login lockout) and `auth_session (user_id) WHERE revoked_at IS NULL`. (SY-002)
11. **The road network isn't loaded.** `ways` / `ways_vertices_pgr` come from `osm2pgrouting`, which isn't part of the Docker setup yet. SD-003, SD-005 and RT-001 need an OSM import step, and `tdx_section_map.way_gid` / `live_edge_speed.way_gid` have no FK to it.
12. **Required coverage is the same every day:** `area.required_from` / `required_to` has no weekday. (SD-006)

## 6. Runtime settings

These come from `docker-compose.yml` and `.env`:

- **The databases are online** (since 2026-12-11): PostgreSQL on Supabase (`POSTGRES_URI`, PostgreSQL 17 with PostGIS 3.3 and pgRouting 3.4) and Neo4j on Neo4j Aura (`NEO4J_URI`, Neo4j 5.27). The shared Supabase database has the full schema, RD/SY included (checked 2026-12-15; only some constraint names differ); `db/migrations/v2_rd_sy.sql` brings an older v2 database to it (see the README).
- **Schema loading.** Into an empty database, as the owner: `schema_tables.sql`, then `db/init/20_reference_data.sql` (retention rules, processing purposes), then `db/init/30_app_role.sql` (the API's role and grants); commands in the README. The two `db/init` files are idempotent, so they can also be applied to an existing database. `graph_schema.cypher` uses `IF NOT EXISTS` throughout and is applied to Aura by hand. The Compose `test-db` service (tests only, kept in memory) loads the three SQL files on every start; for the GFR suite, `backend/tests/run_gfr_integration.ps1` applies `graph_schema.cypher` to `test-neo4j` the same way.
- **Time zone (SY-004).** Supabase runs in Asia/Taipei and `test-db` in `APP_TIMEZONE` (default `Asia/Taipei`); Neo4j Aura runs in UTC and cannot be changed. Columns are TIMESTAMPTZ, so stored instants don't depend on it.
- **Database accounts (RD-009).** The API should use the application role `healthcare_app`; the outbox worker, the scheduler, the seed (`seed` service) and schema changes use the owner. Online, everything uses the user in `POSTGRES_URI` until the role exists there; the tests connect to `test-db` as the role.
- **TLS (SY-003).**
  - The one-shot `certs` service (`backend/scripts/dev_certs.py`) puts a development CA and the API's server certificate in the `certs` volume. It discards the CA's key after signing.
  - Supabase: `sslmode=require` by default, or `verify-full` with Supabase's CA in `POSTGRES_URI`.
  - Neo4j Aura: `neo4j+s://`, the certificate checked against the system's trusted roots.
  - `test-db` and `test-neo4j` are the only plain connections: test rows only, reachable only inside the Compose network.
- **Evidence files and backups (DM-009, DM-011).** These are kept outside the database, on the Docker volumes `evidence_data` (mounted at `/data/evidence`) and `backup_data` (`/data/backups`). Evidence files are encrypted with AES-256-GCM using `EVIDENCE_ENCRYPTION_KEY` (64 hex characters); `evidence_file.encryption_key_id` records which key (`EVIDENCE_KEY_ID`, default `k1`). A backup is one `.tar` with a `pg_dump` of the database and the evidence files as stored; `backup_log` gets one row per backup when it ends (append-only). `backend/scripts/restore_backup.py` restores it into a new database.
- **Versions.** Images are pinned: `pgrouting/pgrouting:17-3.5-3.8.0` (`test-db`, PostgreSQL 17 like Supabase) and the backend's `python:3.12.15-slim-bookworm`.

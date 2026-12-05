# Database design v3.1: PostgreSQL/PostGIS + Neo4j

This design implements [`docs/functional_requirements_v3.md`](../docs/functional_requirements_v3.md). All files are generated from `model.py`. To change the model:

1. Edit `model.py`.
2. In `design/`, run `python model.py .`.
3. Reset the databases: `docker compose down -v && docker compose up -d`. This deletes all data (see the README).

| File | What it is |
| --- | --- |
| `schema_tables.sql` | PostgreSQL DDL: 44 tables, indexes, the graph sync outbox trigger, and the retention and deletion triggers. Docker Compose loads it into an empty database (checked on PostgreSQL 16.9, PostGIS 3.5.2, pgRouting 3.8.0). |
| `graph_schema.cypher` | Neo4j constraints, the node and relationship catalogue, and sketches of the main queries. The Compose service `neo4j-init` applies it (16 uniqueness constraints, 2 indexes). |
| `er_diagram.dot`, `graph_model.dot`, `cross_db_mapping.md` | Also written by `model.py`, but not committed. They hold the ER diagram (tables with a thick green border are projected to Neo4j), the Neo4j graph model, and the shared-ID table in section 2. Render the diagrams with Graphviz, e.g. `dot -Tsvg er_diagram.dot -o er_diagram.svg`. |

The committed `schema_tables.sql` and `graph_schema.cypher` match what `model.py` generates (checked 2026-11-27).

## 1. Which database holds what

**PostgreSQL (with PostGIS and pgRouting) is the system of record for everything.** Every write goes there first.

**Neo4j is a read-only projection.** It holds only what the relationship and scheduling queries need.

| Kind of data | PostgreSQL | Neo4j | Why |
| --- | --- | --- | --- |
| Entities: patients, doctors, clinics, cars, crew, equipment, areas, locations | Full rows | Node with its ID and a few properties | The graph needs the entities to traverse; the full details stay relational. |
| Geometry: areas, points, routes, traffic events | `geometry` columns with GiST indexes | Not stored (a point is kept for display only) | PostGIS does spatial queries; Neo4j gets their results as relationships (`IN_AREA`, `AFFECTS`). |
| Road network and routing | `ways`, `ways_vertices_pgr` (built by `db/roads/osm_to_pgrouting.py` from OpenStreetMap, osm2pgrouting column names), pgRouting, `live_edge_speed`, `tdx_section_map` | None | Routing is pgRouting's job (SD-003, SD-005, RT-001). |
| Scheduling: slots, appointments, patrol schedules, shifts, equipment, unavailability | Full rows; EXCLUDE constraints prevent double booking | Nodes and relationships | GFR-007 to GFR-010 traverse these to list options and alternatives. |
| Real-time: alerts, dispatch proposals, routes, trips (pickups and ER transports) | Full rows | Alert, Route and Trip nodes, `DISPATCHED`, `STOP`, `ASSIGNED_TO` | Lets the graph view show the current situation and which car is busy. |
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
| `trip` | `trip_id` | node `:Trip` |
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
| `appointment.patrol_car_id (home visits only)` | endpoint ids | `(:Appointment)-[:SERVED_BY]->(:PatrolCar)` |
| `appointment.location_id` | endpoint ids | `(:Appointment)-[:AT]->(:Location)` |
| `emergency_alert.patient_id` | endpoint ids | `(:EmergencyAlert)-[:FOR]->(:Patient)` |
| `emergency_alert.location_id` | endpoint ids | `(:EmergencyAlert)-[:AT]->(:Location)` |
| `dispatch` | `dispatch_id` | `(:EmergencyAlert)-[:DISPATCHED]->(:PatrolCar)` |
| `emergency_alert.assigned_doctor_id` | endpoint ids | `(:EmergencyAlert)-[:ASSIGNED_TO]->(:Doctor)` |
| `trip.patient_id` | endpoint ids | `(:Trip)-[:FOR]->(:Patient)` |
| `trip.patrol_car_id` | endpoint ids | `(:Trip)-[:BY]->(:PatrolCar)` |
| `trip.pickup_location_id` | endpoint ids | `(:Trip)-[:PICKUP_AT]->(:Location)` |
| `trip.destination_location_id` | endpoint ids | `(:Trip)-[:DROPOFF_AT]->(:Location)` |
| `trip.appointment_id` | endpoint ids | `(:Trip)-[:BRINGS_TO]->(:Appointment)` |
| `trip.alert_id` | endpoint ids | `(:Trip)-[:RESPONDS_TO]->(:EmergencyAlert)` |
| `route.patrol_car_id` | endpoint ids | `(:Route)-[:DRIVEN_BY]->(:PatrolCar)` |
| `route_stop (home visits)` | `route_stop_id` | `(:Route)-[:STOP]->(:Appointment)` |
| `route_stop (pickups and drop-offs)` | `route_stop_id` | `(:Route)-[:STOP]->(:Trip)` |
| `PostGIS: ST_Intersects(traffic_event.geom, route.geom)` | endpoint ids | `(:TrafficEvent)-[:AFFECTS]->(:Route)` |

## 3. How they stay in sync

1. **Outbox in the same transaction (GFR-004).** Every projected table has an `AFTER INSERT/UPDATE/DELETE` trigger. It writes `(entity, entity_id, op)` to `graph_sync_outbox` inside the same transaction as the change. A rolled-back change leaves no outbox row, and a committed change always leaves one.
2. **Sync worker.** A small Python job reads pending outbox rows in `event_id` order. For each row it re-reads the current PostgreSQL row by ID and applies it to Neo4j with `MERGE` on the key property. The worker always uses the latest state, so replaying a row is harmless (idempotent). It then marks the row `done`.
3. **Spatial relationships are computed in PostGIS during sync:**
   - When a `location` or `area` changes, the worker runs `ST_Covers(area.geom, location.geom)` and rewrites the `IN_AREA` edges of the affected nodes.
   - When a `traffic_event` or `route` changes, it runs `ST_Intersects` and rewrites `AFFECTS`.
4. **`TREATED` is recalculated** from `diagnosis` (IDs and dates only) whenever a diagnosis is inserted or deleted. A delete event carries only `diagnosis_id`, so after a diagnosis is destroyed its `TREATED` edge is recomputed by the reconciliation job (point 6).
5. **Failures (GFR-005).** Failed rows stay `failed` with `attempts` and `last_error`, and are retried with backoff. While a failed row exists for an entity, graph answers about that entity carry a "may be stale" flag.
6. **Reconciliation (GFR-006).** An admin job compares the ID sets of each label in PostgreSQL and Neo4j, reports missing, extra or duplicate items, and re-queues them. The same job can rebuild the whole graph from scratch, because Neo4j holds nothing that isn't in PostgreSQL.
7. **Booking (GFR-011).** Bookings always go to PostgreSQL. The appointment EXCLUDE constraints reject a double booking even if the graph was briefly out of date. The new appointment then reaches Neo4j through the outbox.

**Where this lives in the backend:**

| Part | Location |
| --- | --- |
| Sync worker | `backend/app/workers/outbox_sync.py`, the only code that writes to Neo4j (through `repositories/graph/projection_repository.py`). Its `PROJECTION` table maps each outbox entity to its label or relationship. |
| API reads of Neo4j | Run in READ-mode sessions (`core/graph.read_session`), so Neo4j rejects a write from the API side. |
| Sync status and reconciliation | `GET /api/graph/sync-status`, `GET /api/graph/sync-events`, `POST /api/graph/sync-events/{id}/retries`, `POST /api/graph/reconciliations`. |

## 4. Main changes

**v3 and v3.1 (2026-12-05): six services and one hospital**

- New table `trip`: a pickup to the hospital for a booked hospital appointment (`appointment_pickup`) or an emergency transport to the ER (`emergency_to_er`), one patient, one way. Projected as node `:Trip`.
- `appointment.modality` and `care_request.modality`: `Hospital` / `HomeVisit` / `Remote` (was `Offline` / `Remote`); `diagnosis.modality` also allows `Emergency`. Only a home visit can have a car; only a remote appointment can have a `video_link`.
- `emergency_alert`: `alert_type` (`to_er` / `urgent_doctor`), `assigned_doctor_id`, `doctor_assigned_at`.
- `route_stop`: `stop_type` (`depot` / `home_visit` / `pickup` / `dropoff`) and `trip_id` (replaces `alert_id`).
- The hospital is the one `clinic` row (its location has `location_type='clinic'`, as in v2).
- Triggers: `check_car_free` (no home visit and trip of one car at the same time; pickups only for hospital appointments), `evidence_retention` (evidence retention date), and deleting a diagnosis deletes its evidence rows (still blocked while under retention).

**v2**

**New tables:**

| Area | Tables |
| --- | --- |
| Scheduling | `specialty`, `doctor_slot`, `resource_unavailability`, `care_request`, `dispatch` |
| Real-time | `notification`, `plan_change_log`, `tdx_section_map`, `live_edge_speed` |
| Clinical | `diagnosis_medication` |
| Compliance | `processing_purpose`, `privacy_notice`, `notice_ack`, `retention_rule`, `destruction_request`, `destruction_log` |
| System | `auth_log`, `backup_log`, `graph_sync_outbox` |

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
- **Deleting records:** a trigger blocks deleting a diagnosis or evidence file before its retention date. Nothing sets an evidence file's retention date yet, so evidence deletes are always blocked (section 5).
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

### Schema gaps found 2026-11-27: status on 2026-12-05

| # | Gap | Status |
| --- | --- | --- |
| 1 | Diagnoses couldn't be inserted | Fixed 2026-12-02 (`20_reference_data.sql`) |
| 2 | Evidence retention never set | Fixed in v3.1 (`evidence_retention` trigger) |
| 3 | Destroying a diagnosis blocked by its evidence | Fixed in v3.1 (cascade; still blocked under retention) |
| 4 | Outbox loses the keys `TREATED` needs on delete | Simplified: reconciliation recomputes `TREATED` |
| 5 | Append-only logs not enforced by the database | Simplified: the backend only inserts log rows |
| 6 | Backend connects as a superuser | Accepted for this project; stated in the report |
| 7 | Functions and views named in the requirements | Removed from the requirements; the backend runs these queries |
| 8 | Consent can't store the acknowledgement | `consent.method` records how consent was given |
| 9 | `patrol_schedule` has no date range | Accepted: weekly pattern |
| 10 | No token denylist | Accepted: short token expiry |
| 11 | Road network not loaded | Fixed: `db/roads/osm_to_pgrouting.py` |
| 12 | Required coverage the same every day | Accepted |

The accepted simplifications are listed in `docs/functional_requirements_v3.md`, "Design status".

## 6. Runtime settings

These come from `docker-compose.yml` and `.env`:

- **Schema loading.** `schema_tables.sql` and then `db/init/20_reference_data.sql` (the default retention rules) are mounted into the PostgreSQL image's init directory and run only when the data volume is empty. The reference data file is idempotent, so it can also be applied to an existing database (command in its header). `graph_schema.cypher` is applied by the one-shot `neo4j-init` service on every start; it uses `IF NOT EXISTS` throughout.
- **Time zone (SY-004).** PostgreSQL `timezone` and Neo4j `db.temporal.timezone` are both set from `APP_TIMEZONE` (default `Asia/Taipei`). Columns are TIMESTAMPTZ, so stored instants don't depend on it.
- **Evidence files and backups (DM-009, DM-011).** These are kept outside the database, on the Docker volumes `evidence_data` (mounted at `/data/evidence`) and `backup_data` (`/data/backups`).
- **Versions.** Images are pinned: `pgrouting/pgrouting:16-3.5-3.8.0` and `neo4j:5.26.32-community`.

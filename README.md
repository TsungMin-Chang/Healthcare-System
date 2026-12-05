# ADB Final Project: Mobile Healthcare System

Backend for the 2026 Advanced Database Systems final project: a healthcare system for Hsinchu City with
one hospital, patrol cars, spatial routing and graph-based scheduling. Six services: hospital appointments,
home care visits (the doctor travels in the patrol car), remote diagnosis (video-call link from the hospital
system), pickups to the hospital, emergency transport to the ER, and urgent doctor assignment.

* **PostgreSQL 16 + PostGIS 3.5 + pgRouting 3.8** is the system of record.
* **Neo4j 5 (LTS)** is a read-only projection for relationship and scheduling queries.
  It is kept in sync by an outbox worker.
* **FastAPI** backend (Python 3.12, Pydantic v2, SQLAlchemy 2 + psycopg 3, official neo4j driver).

**Status: skeleton.** The API contract is complete (147 operations, see `docs/openapi.json`).
Every endpoint except `GET /health` returns `501 Not Implemented` with the requirement IDs
it serves. Business logic comes next.

Inputs: [`docs/2026 ADB Final Project Specifications.pdf`](docs/2026%20ADB%20Final%20Project%20Specifications.pdf),
[`docs/functional_requirements_v3.md`](docs/functional_requirements_v3.md),
[`design/database_design.md`](design/database_design.md).

## Quick start

Prerequisite: Docker Desktop (Compose v2). (You need to download it by yourself)

```bash
cp .env.example .env          # then replace every "change-me" value
docker compose up -d --build
docker compose ps             # postgres, neo4j, backend healthy; neo4j-init "Exited (0)"
curl http://localhost:8000/health
```

On first start:

* PostgreSQL runs `design/schema_tables.sql` (44 tables, triggers, extensions), then
  `db/init/20_reference_data.sql` (the default retention rules; without them no diagnosis can be saved).
* The one-shot `neo4j-init` service applies `design/graph_schema.cypher` (16 uniqueness constraints and 2 indexes).

Both happen **only when the data volumes are empty**. After changing the design, reset with
`docker compose down -v && docker compose up -d`. This **deletes all data**.
The reference data alone can be applied to an existing database without a reset:

```bash
docker compose up -d postgres   # recreates the container so it sees the file; data is kept
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/20_reference_data.sql'
```

### Road map and demo data

The routing queries need the Hsinchu City road network, and the demo needs data. Run once, in PowerShell,
from the project folder (Docker running):

```powershell
# 1. build the road network from OpenStreetMap (downloads 1-3 minutes; writes db/roads/hsinchu_roads.sql)
docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim python db/roads/osm_to_pgrouting.py

# 2. load roads, then demo data, into the local database
docker compose cp db/roads/hsinchu_roads.sql postgres:/tmp/
docker compose cp db/seed/seed_synthetic.sql postgres:/tmp/
docker compose exec postgres psql -U healthcare -d healthcare -v ON_ERROR_STOP=1 -f /tmp/hsinchu_roads.sql
docker compose exec postgres psql -U healthcare -d healthcare -v ON_ERROR_STOP=1 -f /tmp/seed_synthetic.sql
```

* The seed empties the data tables and refills them; dates move to the day you load it. Run it again for a clean demo.
* Demo logins: `admin`, `custodian`, `dr01`-`dr12`, `crew01`-`crew15`, `pt01`-`pt40`, password `demo1234`
  (stored as an Argon2id hash, as SY-002 requires).
* People and clinic names are in English or Hanyu Pinyin (e.g. `Chen Yijun`). Street names come from OpenStreetMap:
  the English name (`name:en`) when the road has one, otherwise the Chinese name.
* Besides their home, some patients have a work place, a day care centre or a relative's home
  (`patient_location`, not primary), and several alerts happen away from home (market, railway station, bike path).
* Route planning demo (SD-003): patrol car 1 has four home visits in the North area 3 days after the load day
  (09:00-11:00), booked in the order of the shortest road route. Plan them with `POST /api/routes` for that date, area 1, car 1.
* To change the data, edit `db/seed/make_seed.py` and run
  `docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim python db/seed/make_seed.py`.
* Add `db/roads/hsinchu.osm` and `db/roads/hsinchu_roads.sql` to `.gitignore` (large, re-creatable).
* Show "© OpenStreetMap contributors" on the map and the poster.

### Shared online database (Supabase)

1. Create a Supabase project (region Singapore or Tokyo). Use a password of letters and digits only.
2. **Database → Extensions:** enable `postgis`, `pgrouting`, `btree_gist`.
3. **Connect → Session pooler** (port 5432; not the transaction pooler). Save the URI in PowerShell, with your
   password and `?sslmode=require` at the end:
   `$env:SUPA = "postgresql://postgres.<ref>:<password>@<host>.pooler.supabase.com:5432/postgres?sslmode=require"`
4. Copy the files into the local postgres container (its `psql` talks to Supabase), then run them in order:

   ```powershell
   foreach ($f in "design/schema_tables.sql","db/init/20_reference_data.sql","db/roads/hsinchu_roads.sql","db/seed/seed_synthetic.sql","db/supabase/supabase_lockdown.sql") { docker compose cp $f postgres:/tmp/ }
   foreach ($f in "schema_tables.sql","20_reference_data.sql","hsinchu_roads.sql","seed_synthetic.sql","supabase_lockdown.sql") { docker compose exec postgres psql "$env:SUPA" -v ON_ERROR_STOP=1 -f /tmp/$f }
   ```

5. Point the backend at Supabase in `.env` (host, port 5432, user `postgres.<ref>`, password, `POSTGRES_SSLMODE=require`).

`supabase_lockdown.sql` closes Supabase's automatic public API on the tables; the backend is not affected.
The free plan pauses a project after about a week without use: check it the day before the demo.
Re-run only the seed line to refresh the demo data.

Optional services (Compose profiles):

| Command | Adds |
| --- | --- |
| `docker compose --profile tools up -d` | pgAdmin |
| `docker compose --profile workers up -d` | `outbox-worker` (PostgreSQL to Neo4j sync) and `scheduler` (TDX fetch every 5 min, daily backup, slot generation, integrity check, unsigned-record check). Both are placeholders for now: the outbox worker logs "not implemented" and exits; each scheduled job logs a warning when it fires. |

## URLs

| What | URL | Notes |
| --- | --- | --- |
| API docs (Swagger UI) | http://localhost:8000/docs | Click **Authorize** and paste a dev token (below) |
| ReDoc | http://localhost:8000/redoc | |
| OpenAPI spec | http://localhost:8000/openapi.json | Committed copy: `docs/openapi.json` |
| Health | http://localhost:8000/health | Server time vs. DB time (SY-004); 503 if a DB is down |
| Neo4j Browser | http://localhost:7474 | Connect URL `bolt://localhost:7687`, user `neo4j`, password `NEO4J_PASSWORD` |
| PostgreSQL | `localhost:5433` | DB `healthcare`, user `healthcare`. Host port 5433 avoids a local PostgreSQL on 5432 |
| pgAdmin | http://localhost:5050 | `--profile tools`; server pre-registered, asks for `POSTGRES_PASSWORD` |

Ports are configurable in `.env` (`*_HOST_PORT`).

## Everyday commands

```bash
# Call stub endpoints before login exists: print a JWT and paste it into Swagger "Authorize"
docker compose exec backend python scripts/dev_token.py --role admin       # or doctor/patient/crew/custodian

docker compose exec backend pytest                                         # tests
docker compose exec backend python scripts/export_openapi.py              # refresh docs/openapi.json
python backend/scripts/requirements_map.py --update-readme                # refresh the table below (stdlib only)
docker compose exec backend python scripts/seed_synthetic.py --plan       # synthetic data plan (stub)

docker compose exec postgres psql -U healthcare -d healthcare
docker compose exec neo4j cypher-shell -u neo4j -p "<NEO4J_PASSWORD>"
docker compose logs -f backend
```

The backend reloads on code changes (source is bind-mounted; polling is enabled because
file events don't cross Windows bind mounts).

**Changing the schema:** edit `design/model.py`, then run `cd design && python model.py .`
to regenerate `schema_tables.sql`, `graph_schema.cypher` and the diagrams, then reset the volumes and reload
the road network and the demo data. Never hand-edit the generated SQL.

## What to build first

Build what the course spec's queries and the demo need, in this order; everything else can stay 501 until then.

1. Login (SY-002) and the access log helper (RD-009): every clinical read, change, upload and download writes a row.
2. Spec queries: car coverage (SD-002), visit route (SD-003), options for a request (GFR-010, Neo4j),
   a patient's diagnoses in time order with evidence and viewers (RD-001), evidence expiring in 30 days (DM-002).
3. Booking (GFR-011), pickup requests (PAT-003), diagnosis and evidence upload with consent, identity and hash checks
   (RD-002 to RD-004, DM-007, DM-010, DM-011).
4. The Neo4j sync worker (GFR-004): about 7,800 pending outbox events after the seed build the whole graph.
5. Real-time: TDX fetch (RT-001), road blocks and rerouting (RT-002, RT-003), ER dispatch (RT-005, RT-006),
   unavailability and notifications (RT-008 to RT-012).

## Project layout

```text
.
├── docker-compose.yml          postgres (pgrouting image), neo4j, neo4j-init, backend; profiles: tools, workers
├── .env.example                every setting, no real secrets
├── db/
│   ├── init/20_reference_data.sql  reference data loaded after the schema (retention rules)
│   └── pgadmin/servers.json    pre-registers the database in pgAdmin
├── design/                     data model (model.py generates schema_tables.sql + graph_schema.cypher)
├── docs/                       course spec, functional requirements, openapi.json (generated)
└── backend/
    ├── Dockerfile, requirements*.txt, pyproject.toml
    ├── app/
    │   ├── main.py             app factory, lifespan (DB engine + Neo4j driver), OpenAPI tweaks
    │   ├── api/                controllers: FastAPI routers only (validation + HTTP mapping)
    │   │   ├── health.py       GET /health (implemented)
    │   │   ├── deps.py         role guards (allow(...)), shared error responses
    │   │   ├── annotations.py  docstring -> summary, x-requirements, x-roles
    │   │   └── routes/         auth, patients, spatial, scheduling, graph, diagnosis, records, realtime, admin
    │   ├── schemas/            Pydantic request/response models per module; enums mirror DB CHECKs
    │   ├── services/           business logic; the only layer that touches both databases
    │   ├── repositories/
    │   │   ├── postgres/       one repository per aggregate (27) + health probe
    │   │   └── graph/          read-only query repositories + projection_repository (sync worker only)
    │   ├── core/               config (env), database, graph, security (JWT + roles), timeutils, errors, storage
    │   └── workers/            outbox_sync.py, scheduler.py, jobs/ (tdx_fetch, backup, slot_generation, ...)
    ├── scripts/                export_openapi, requirements_map, dev_token, seed_synthetic (stub)
    └── tests/                  pytest; test_health.py
```

## Architecture

```text
client ──HTTP──▶ api (controllers) ──▶ services ──▶ repositories/postgres ──▶ PostgreSQL (system of record)
                                          │                                        │ triggers write graph_sync_outbox
                                          └──▶ repositories/graph (READ only) ◀──── Neo4j ◀── workers/outbox_sync
```

* **Controllers** (`api/`) validate input and map results and errors to HTTP. No business logic.
* **Services** own transactions, enforce row-level access rules (SY-002), and are the only
  code that uses both databases.
* **Repositories** do data access only and never commit.
* **Neo4j is written only by the sync worker.** API graph repositories open READ-mode
  sessions (`core/graph.read_session`), so Neo4j rejects any write from the API side.
* **Consistency (GFR-004/005).** A change and its outbox row commit together. The worker
  re-reads the current row and MERGEs it on the PostgreSQL id, so replays are idempotent.
  Failed rows are retried, and answers built from stale entities carry `graph_may_be_stale`.
  Bookings always re-check conflicts in PostgreSQL (EXCLUDE constraints).

## API conventions

* **Base path** `/api` (unversioned). Resources are plural kebab-case nouns (`/care-requests`,
  `/evidence-files`), with sub-resources for ownership (`/patients/{id}/consents`).
  Actions are modelled as nouns (`.../withdrawal`, `.../recalculations`, `.../retries`).
* **Methods and status codes:**

  | Call | Success status |
  | --- | --- |
  | GET | 200 |
  | POST that creates | 201 |
  | POST that starts async work | 202 |
  | PATCH | 200 |
  | DELETE, PUT position | 204 |

  Errors: 401 missing or invalid token, 403 wrong role, 404 not found, 409 conflict
  (double booking, retention lock, signed record), 422 validation, 501 not implemented,
  503 database down (`/health`).
* **One error format**, RFC 9457 Problem Details (`application/problem+json`):

  ```json
  {"type": "about:blank", "title": "Conflict", "status": 409, "code": "booking_conflict",
   "detail": "Doctor 12 already has an appointment between 09:00 and 09:30.", "instance": "/api/appointments"}
  ```

  422 responses add `errors: [{loc, msg, type}]`. 501 responses add `requirements: [...]`.
* **Time.** All timestamps are ISO 8601 **with offset** (`2026-12-01T10:00:00+08:00`), and
  naive values are rejected with 422. In query strings, encode `+` as `%2B` or use `Z`.
  Date-only and TIME values (e.g. `date=2026-12-01`, patrol schedule `start_time`) are read
  in `APP_TIMEZONE`. Event times (`reported_at`, `given_at`, log rows) come from the database
  clock, never from the client (SY-004).
* **Geometry** is GeoJSON (RFC 7946), `[longitude, latitude]`, WGS 84 / SRID 4326.
  Resources carry a `geometry` (or `point`) member. Map layers (`/patrol-car-positions`,
  `/traffic-impacts`) return a `FeatureCollection`.
* **Pagination:** `?limit=50&offset=0` returns `{items, total, limit, offset}`.
* **Auth:** `Authorization: Bearer <JWT>`. Each operation lists its roles (`x-roles`) and the
  requirement IDs it serves (`x-requirements`) in the OpenAPI spec. Public endpoints:
  `/health`, `POST /auth/login`, `GET /privacy-notices[/{version}]`.
* `day_of_week` is 0 = Sunday ... 6 = Saturday, matching PostgreSQL `EXTRACT(DOW)`.
* **Docstring convention:** each endpoint's first docstring line ends with the requirement
  IDs it serves, e.g. `"""Get one area. (SD-001, SD-004)"""`. The table below is generated
  from those IDs.

## Requirement → endpoint map

Paths are relative to `/api`, except `/health`.

<!-- requirements-map:start (generated by backend/scripts/requirements_map.py) -->
| ID | Requirement | Endpoint(s) |
| --- | --- | --- |
| SD-001 | Store and retrieve patient locations, patrol car service area boundaries, and ... | `/areas` GET, POST<br>`/areas/{area_id}` GET, PATCH<br>`/locations` POST<br>`/locations/{location_id}` GET<br>`/patients` POST<br>`/patients/{patient_id}/locations` GET, POST<br>`/patients/{patient_id}/locations/{patient_location_id}` PATCH<br>`/patrol-cars` POST<br>`/patrol-schedules` GET, POST<br>`/patrol-schedules/{patrol_schedule_id}` GET, PATCH, DELETE |
| SD-002 | Return the service areas covering the visit location and the patrol cars ... | `/coverages` GET |
| SD-003 | Calculate a visit order and driving route using total road distance as the ... | `/routes` GET, POST<br>`/routes/{route_id}` GET |
| SD-004 | Display coverage query results and planned routes on a map, with the relevant ... | `/areas` GET<br>`/areas/{area_id}` GET<br>`/coverage-gaps` GET<br>`/coverages` GET<br>`/patrol-car-positions` GET<br>`/routes` GET<br>`/routes/{route_id}` GET<br>`/traffic-impacts` GET |
| SD-005 | Return the road route with the shortest estimated travel time and report that ... | `/emergency-alerts/{alert_id}/dispatches` POST<br>`/travel-estimates` GET |
| SD-006 | Compare required coverage with patrol car assignments and operating schedules ... | `/areas/{area_id}` PATCH<br>`/coverage-gaps` GET |
| GFR-001 | Create uniquely identified graph nodes for Patient, Doctor, Specialty, Clinic ... | **none** (see below) |
| GFR-002 | Represent the ER model's links as typed relationships, including: patient ... | **none** (see below) |
| GFR-003 | Enforce uniqueness of each (label, source ID) pair | **none** (see below) |
| GFR-004 | Update graph nodes and relationships only from committed relational records ... | `/graph/sync-events` GET<br>`/graph/sync-status` GET |
| GFR-005 | Keep the change for retry and shall not report the failed part of the graph as ... | `/care-requests/{request_id}/doctor-candidates` GET<br>`/care-requests/{request_id}/options` GET<br>`/graph/sync-events` GET<br>`/graph/sync-events/{event_id}/retries` POST<br>`/graph/sync-status` GET |
| GFR-006 | The administrator shall be able to run a reconciliation that identifies ... | `/graph/reconciliations` POST |
| GFR-007 | Traverse the graph to return doctors who have the required specialty, practice ... | `/care-requests/{request_id}/doctor-candidates` GET<br>`/care-requests/{request_id}/options` GET<br>`/doctors/{doctor_id}/slots` GET<br>`/specialties` GET |
| GFR-008 | Identify patrol cars eligible for each candidate slot based on status ... | `/care-requests/{request_id}/options` GET<br>`/care-requests/{request_id}/patrol-car-candidates` GET<br>`/patrol-cars/{patrol_car_id}/equipment` GET |
| GFR-009 | Detect when a proposed doctor, time slot, patrol car, crew member, or required ... | `/care-requests/{request_id}/doctor-candidates` GET<br>`/care-requests/{request_id}/options` GET<br>`/care-requests/{request_id}/patrol-car-candidates` GET |
| GFR-010 | Show all feasible options, each a combination of doctor, time slot, and (for ... | `/appointments/{appointment_id}/alternatives` GET<br>`/care-requests/{request_id}/options` GET |
| GFR-011 | Book it as an appointment in PostgreSQL in one transaction, re-checking for ... | `/appointments` POST<br>`/appointments/{appointment_id}` PATCH |
| GFR-012 | An authorized user shall be able to view the relationships of a selected ... | `/graph/neighborhoods` GET |
| RD-001 | List all of the patient's diagnoses (remote diagnoses first, filterable by ... | `/diagnoses/{diagnosis_id}` GET<br>`/diagnoses/{diagnosis_id}/evidence-files` GET<br>`/evidence-files/{evidence_id}` GET<br>`/patients/{patient_id}/diagnoses` GET |
| RD-002 | Provide a page for the doctor to record a remote diagnosis linked to an ... | `/diagnoses` POST<br>`/diagnoses/{diagnosis_id}` PATCH |
| RD-003 | Allow the doctor to upload evidence files (images or videos) and link them to ... | `/diagnoses/{diagnosis_id}/evidence-files` GET, POST |
| RD-004 | Require the doctor to confirm the patient's identity and record the method used ... | `/diagnoses` POST |
| RD-005 | Allow the doctor to update a diagnosis status (current → past) and shall keep a ... | `/diagnoses/{diagnosis_id}/status-changes` GET, POST |
| RD-006 | Allow the patient (or guardian/agent) to give or withdraw consent separately ... | `/patients/{patient_id}/consents` GET, POST<br>`/patients/{patient_id}/consents/{consent_id}/withdrawal` POST |
| RD-007 | Allow the patient to view their own diagnosis results, prescribed medication ... | `/diagnoses/{diagnosis_id}` GET<br>`/patients/{patient_id}/diagnoses` GET |
| RD-008 | Allow the patient to upload images or videos of their symptoms for an upcoming ... | `/appointments/{appointment_id}/evidence-files` GET, POST<br>`/evidence-files/{evidence_id}` PATCH |
| RD-009 | Record every view, edit, upload, download, copy, and deletion of diagnosis ... | `/access-logs` GET<br>`/diagnoses/{diagnosis_id}` GET, PATCH<br>`/diagnoses/{diagnosis_id}/evidence-files` POST<br>`/evidence-files/{evidence_id}/content` GET<br>`/patients/{patient_id}/diagnoses` GET |
| DM-001 | Compute and store a retention end date for each diagnosis record and evidence ... | `/diagnoses` POST<br>`/expiring-records` GET<br>`/retention-rules` GET |
| DM-002 | List diagnosis records and evidence files whose retention period ends within ... | `/expiring-records` GET |
| DM-003 | Block deletion of any record before its retention end date or when it has no ... | `/destruction-requests` GET, POST<br>`/destruction-requests/{request_id}` GET, PATCH |
| DM-004 | Remove its contents and evidence files so they cannot be recovered through the ... | `/destruction-logs` GET<br>`/destruction-requests/{request_id}` PATCH |
| DM-005 | Mark a diagnosis record as unsigned until the doctor signs it, flag records not ... | `/diagnoses/{diagnosis_id}` PATCH<br>`/diagnoses/{diagnosis_id}/signatures` POST<br>`/unsigned-diagnoses` GET |
| DM-006 | Record, for each type of sensitive data processing (clinical record, recording ... | `/patients/{patient_id}/consents` POST<br>`/processing-purposes` GET, POST |
| DM-007 | Block recording, evidence upload, and data sharing unless the patient (or ... | `/appointments/{appointment_id}/evidence-files` POST<br>`/diagnoses` POST<br>`/diagnoses/{diagnosis_id}/evidence-files` POST<br>`/patients/{patient_id}/consent-status` GET |
| DM-008 | Show a privacy notice (purpose, data categories, use, retention, rights) and ... | `/patients` POST<br>`/patients/{patient_id}/notice-acknowledgements` POST<br>`/privacy-notices` GET, POST<br>`/privacy-notices/{notice_version}` GET |
| DM-009 | Back up the clinical database and the evidence file store daily to a separate ... | `/backups` GET, POST |
| DM-010 | Prove that each stored evidence file is unchanged: it shall compute a SHA-256 ... | `/appointments/{appointment_id}/evidence-files` POST<br>`/diagnoses/{diagnosis_id}/evidence-files` POST<br>`/evidence-files/{evidence_id}` GET<br>`/evidence-files/{evidence_id}/content` GET<br>`/evidence-files/{evidence_id}/integrity-checks` POST |
| DM-011 | Store evidence files encrypted at rest, outside the database, and serve them ... | `/appointments/{appointment_id}/evidence-files` POST<br>`/diagnoses/{diagnosis_id}/evidence-files` POST<br>`/evidence-files/{evidence_id}/content` GET |
| DM-012 | Apply a configurable retention rule per evidence type (image, video), so that ... | `/retention-rules` GET, POST |
| RT-001 | Fetch live traffic data (road speeds and incidents) from Taiwan's TDX platform ... | `/traffic-feed/refreshes` POST<br>`/traffic-feed/status` GET<br>`/travel-estimates` GET |
| RT-002 | The crew or the administrator shall be able to mark a road segment as blocked ... | `/traffic-events` GET, POST<br>`/traffic-events/{traffic_event_id}` GET, PATCH |
| RT-003 | Recalculate the remaining route and show the new route and arrival times on the ... | `/routes/{route_id}/recalculations` POST<br>`/traffic-events` POST<br>`/traffic-events/{traffic_event_id}` PATCH |
| RT-004 | Display all active traffic disruptions on the map and highlight the routes ... | `/traffic-events` GET<br>`/traffic-impacts` GET |
| RT-005 | A patient (or guardian), doctor, or administrator shall be able to raise an ... | `/emergency-alerts` GET, POST<br>`/emergency-alerts/{alert_id}` GET, PATCH |
| RT-006 | Find the available patrol cars with the shortest road travel time (not ... | `/dispatches/{dispatch_id}` GET, PATCH<br>`/emergency-alerts` GET<br>`/emergency-alerts/{alert_id}/dispatches` GET, POST |
| RT-007 | Reorder the remaining visits by urgency, then distance, show which existing ... | `/dispatches/{dispatch_id}` PATCH<br>`/reassignment-proposals` GET<br>`/routes/{route_id}` GET |
| RT-008 | List the affected appointments, propose alternatives from GFR-010, and notify ... | `/appointments/{appointment_id}/alternatives` GET<br>`/doctors/{doctor_id}/slots` GET<br>`/resource-unavailabilities` GET, POST<br>`/resource-unavailabilities/{unavailability_id}` DELETE |
| RT-009 | The administrator shall be able to mark a patrol car unavailable for a time ... | `/resource-unavailabilities` GET, POST<br>`/resource-unavailabilities/{unavailability_id}` DELETE |
| RT-010 | Propose reassigning its remaining visits to other patrol cars covering the same ... | `/reassignment-proposals` GET<br>`/reassignments` POST |
| RT-011 | Notify a patient when their appointment time or the patrol car's ETA changes by ... | `/notifications` GET<br>`/notifications/{notification_id}` PATCH |
| RT-012 | Notify a patient when the doctor becomes unavailable for their appointment and ... | `/appointments/{appointment_id}` PATCH<br>`/appointments/{appointment_id}/alternatives` GET<br>`/notifications` GET<br>`/notifications/{notification_id}` PATCH |
| RT-013 | The administrator shall be able to view each patrol car's live position and ... | `/patrol-car-positions` GET<br>`/patrol-cars/{patrol_car_id}/position` PUT |
| PAT-001 | Register a new patient or update an existing one, with contact details ... | `/locations` POST<br>`/patients` GET, POST<br>`/patients/{patient_id}` GET, PATCH<br>`/patients/{patient_id}/locations` GET, POST |
| PAT-002 | A patient (or the administrator on their behalf) shall be able to submit a care ... | `/care-requests` GET, POST<br>`/care-requests/{request_id}` GET, PATCH |
| ADM-001 | The administrator shall be able to review the visits of a day and the patrol ... | `/appointments` GET<br>`/appointments/{appointment_id}` GET<br>`/crew-assignments` GET |
| ADM-002 | The administrator shall be able to manage doctors, clinics, patrol cars, crew ... | `/clinics` GET, POST<br>`/clinics/{clinic_id}` GET, PATCH<br>`/crew-assignments` GET, POST<br>`/crew-assignments/{assignment_id}` DELETE<br>`/crew-members` GET, POST<br>`/crew-members/{crew_member_id}` GET, PATCH<br>`/doctors` GET, POST<br>`/doctors/{doctor_id}` GET, PATCH<br>`/doctors/{doctor_id}/availabilities` GET, POST<br>`/doctors/{doctor_id}/availabilities/{availability_id}` DELETE<br>`/equipment` GET, POST<br>`/equipment/{equipment_id}` GET, PATCH<br>`/patrol-cars` GET, POST<br>`/patrol-cars/{patrol_car_id}` GET, PATCH<br>`/patrol-cars/{patrol_car_id}/equipment` GET, POST<br>`/patrol-cars/{patrol_car_id}/equipment/{car_equipment_id}` PATCH, DELETE<br>`/specialties` GET, POST |
| SY-001 | Log every real-time plan change: the trigger, the old plan, the new plan, who ... | `/dispatches/{dispatch_id}` PATCH<br>`/plan-changes` GET<br>`/plan-changes/{change_id}` GET<br>`/reassignments` POST<br>`/routes/{route_id}/recalculations` POST |
| SY-002 | Every user shall authenticate before using the system, and access shall follow ... | `/auth-logs` GET<br>`/auth/login` POST<br>`/auth/logout` POST<br>`/auth/me` GET<br>`/patients/{patient_id}/diagnoses` GET<br>`/users` GET, POST<br>`/users/{user_id}` GET, PATCH |
| SY-003 | All transmission of medical records, evidence files, and credentials between ... | `/evidence-files/{evidence_id}/content` GET |
| SY-004 | All servers shall use synchronized time (NTP), and timestamps shall be stored ... | `/health` GET |
| SY-005 | Be loaded with synthetic data only (no real patients), covering all demo ... | **none** (see below) |
<!-- requirements-map:end -->

### Requirements with no endpoint, or only part of one

| ID | Why | Where it lives instead |
| --- | --- | --- |
| GFR-001, GFR-002, GFR-003 | Creating graph nodes and relationships and keeping their keys unique is the sync worker's job, not an HTTP call. | `workers/outbox_sync.py` (+ `repositories/graph/projection_repository.py`) and the constraints in `design/graph_schema.cypher`. Observable through `GET /graph/neighborhoods`, `GET /graph/sync-status` and Neo4j Browser. |
| SY-005 | Synthetic data loading is a script. | `backend/scripts/seed_synthetic.py` (stub). |
| DM-007 (sharing), RD-009 (`copy`) | The requirements never define a sharing/export feature, so no endpoint shares or copies a record. A `sharing` consent can be recorded and checked, but nothing uses it yet. | Needs a requirement first, e.g. `POST /diagnoses/{id}/exports`. |
| SY-003 | TLS is infrastructure. The dev stack uses plain HTTP, `sslmode=prefer` and unencrypted Bolt. | Add a TLS reverse proxy, `ssl=on` in PostgreSQL, and Bolt TLS in Neo4j; set `POSTGRES_SSLMODE=verify-full`. |
| DM-009 (restore) | The tested restore procedure is a script plus documentation. | `workers/jobs/backup.py` notes; restore script to be written. |
| RT-011, RT-012 (push) | Notifications are pull-only (`GET /notifications`). Push (WebSocket/SSE) is not specified. | Add later if the demo needs it. |

## Known simplifications

The database covers every requirement. Where this project is simpler than a production hospital system
(access log enforced by the backend, owner database user, weekly patrol schedules, logout by token expiry,
cloud region outside Taiwan), the list is in `docs/functional_requirements_v3.md`, "Design status".
State them in the report.

## Notes

* **Synthetic data only.** Never load real patients, real national IDs, or images or videos
  of real people. Evidence files and backups live in Docker volumes and are git-ignored.
* **Backups:** the backup job will need a PostgreSQL 16 `pg_dump` (Debian's default client
  is 15). Add the PGDG apt repository to the image, or run the job from the database image.

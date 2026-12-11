# ADB Final Project: Mobile Healthcare System

Backend for the 2026 Advanced Database Systems final project: a mobile healthcare system
with patrol cars, remote diagnosis, spatial routing and graph-based scheduling.

* **PostgreSQL + PostGIS + pgRouting** is the system of record, online on **Supabase**. The schema
  is written for PostgreSQL 16 or newer; the tests use PostgreSQL 16 + PostGIS 3.5 + pgRouting 3.8.
* **Neo4j 5**, online on **Neo4j Aura**, is a read-only projection for relationship and
  scheduling queries. It is kept in sync by an outbox worker.
* **FastAPI** backend (Python 3.12, Pydantic v2, SQLAlchemy 2 + psycopg 3, official neo4j driver).

**Status.** The API contract is complete (147 operations, see `docs/openapi.json`).
Implemented:

* the **diagnosis records module** (RD-001 ... RD-009: diagnoses of hospital, home visit and
  remote appointments, status history, evidence files, consent, access log; 18 endpoints);
* the **system requirements** (SY-001 ... SY-005):
  * login, logout and accounts, with revocable sessions (SY-002);
  * the plan change log (SY-001);
  * TLS for every connection (SY-003);
  * `GET /health` and time zones (SY-004);
  * the synthetic data seed (SY-005).

Every other endpoint returns `501 Not Implemented` with the requirement IDs it serves.

Inputs: [`docs/2026 ADB Final Project Specifications.pdf`](docs/2026%20ADB%20Final%20Project%20Specifications.pdf),
[`docs/functional_requirements_v3.md`](docs/functional_requirements_v3.md) (current; v2 is kept for its
change history), [`design/database_design.md`](design/database_design.md).

## Quick start

Prerequisite: Docker Desktop (Compose v2). (You need to download it by yourself)

The databases are online: PostgreSQL on Supabase and Neo4j on Neo4j Aura. Docker runs only the
backend (and, for the tests, a throwaway PostgreSQL).

```bash
cp .env.example .env          # then fill in POSTGRES_URI, NEO4J_* and every "change-me" value
docker compose up -d --build
docker compose ps             # backend healthy; certs "Exited (0)"
docker compose cp backend:/certs/ca/ca.crt dev-ca.crt
curl --cacert dev-ca.crt https://localhost:8000/health   # Windows curl: add --ssl-no-revoke
```

`GET /health` shows which servers the API reached (PostgreSQL 17 on Supabase, `Neo4j Kernel ...
aura`). `.env` needs:

* `POSTGRES_URI`: the Supabase session-pooler connection string (Project Settings -> Database ->
  Connection string).
* `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`: from the Aura credentials file. `NEO4J_DATABASE`
  can stay empty (the instance's default database).
* `JWT_SECRET` and `EVIDENCE_ENCRYPTION_KEY` (64 hex characters; generate with
  `python -c "import secrets; print(secrets.token_hex(32))"`). Keep a copy of the key outside the
  server: without it the stored evidence files cannot be decrypted.

### The online databases

* **The shared Supabase database has the teammates' schema** (checked 2026-12-11). It does not
  yet have what this branch's RD and SY code needs: `auth_session`, `consent.proof`,
  `appointment.video_link`, the logged read functions and triggers, the `healthcare_app` role, and
  the `HomeVisit` value (it still uses `Offline`). Until the team applies one merged schema to it,
  login and the diagnosis endpoints fail against it; nothing here changes it.
* **The API connects as the user in `POSTGRES_URI`** (Supabase's `postgres`), not as the
  restricted `healthcare_app` role, so RD-009's "no direct SELECT on clinical tables" is checked
  only by the tests for now. Once the role exists online, give the backend a URI with that role.
* **TLS (SY-003):** Supabase uses `sslmode=require` (encrypted, certificate not checked). To check
  it, download the CA from Supabase (Project Settings -> Database -> SSL), save it as
  `backend/supabase-ca.crt` and append `?sslmode=verify-full&sslrootcert=/app/supabase-ca.crt` to
  `POSTGRES_URI`. Aura's `neo4j+s://` checks the certificate against the system's trusted roots.
* **Time zone (SY-004):** Supabase runs in Asia/Taipei; Aura runs in UTC and cannot be
  configured. Timestamps keep their offset, so only the zone shown by `/health` differs.
* **Loading the schema into an empty database** (a new Supabase project, or the shared one once
  the team agrees on a merged schema): as the owner, from the project folder, in this order.
  Without the reference data no diagnosis or consent can be saved.

  ```bash
  psql "$POSTGRES_URI" -v ON_ERROR_STOP=1 -f design/schema_tables.sql       # 44 tables, triggers, logged read functions
  psql "$POSTGRES_URI" -v ON_ERROR_STOP=1 -f db/init/20_reference_data.sql  # retention rules, processing purposes
  POSTGRES_APP_PASSWORD=<password> psql "$POSTGRES_URI" -v ON_ERROR_STOP=1 -f db/init/30_app_role.sql
  ```

  `design/graph_schema.cypher` (15 uniqueness constraints and 2 indexes, all `IF NOT EXISTS`)
  goes into Aura through the Aura console's Query tab or `cypher-shell -a "$NEO4J_URI" -u "$NEO4J_USER" -f
  design/graph_schema.cypher` (it asks for the password).
* **Migrations.** Schema changes for a database that already exists come in `db/migrations`,
  applied once. FR v3 (the three services and the remote video-call link) needs
  `psql "$POSTGRES_URI" -v ON_ERROR_STOP=1 -f db/migrations/v3_services_video_link.sql`. On the
  shared Supabase, run it only once the team agrees: code that still writes `Offline` stops working.
* **The seed loads only an empty database** and never changes existing data (see "Synthetic data").

Optional services (Compose profiles):

| Command | Adds |
| --- | --- |
| `docker compose --profile seed run --rm seed` | Loads the synthetic demo data once (SY-005); see "Synthetic data" below. |
| `docker compose --profile workers up -d` | `outbox-worker` (PostgreSQL to Neo4j sync) and `scheduler` (TDX fetch every 5 min, daily backup, slot generation, integrity check, unsigned-record check). Both are placeholders for now: the outbox worker logs "not implemented" and exits; each scheduled job logs a warning when it fires. |
| `docker compose --profile test run --rm tests` | Runs pytest against `test-db`, a throwaway PostgreSQL 16 + PostGIS + pgRouting with this branch's schema, kept in memory. The tests never see the online databases' settings. |

## URLs

| What | URL | Notes |
| --- | --- | --- |
| API docs (Swagger UI) | https://localhost:8000/docs | `POST /api/auth/login` ("Try it out"), then paste `access_token` into **Authorize** |
| ReDoc | https://localhost:8000/redoc | |
| OpenAPI spec | https://localhost:8000/openapi.json | Committed copy: `docs/openapi.json` |
| Health | https://localhost:8000/health | Server time vs. DB time (SY-004); 503 if a DB is down |
| Supabase dashboard | https://supabase.com/dashboard | Table editor and SQL editor of the project in `POSTGRES_URI` |
| Neo4j Aura console | https://console.neo4j.io | Query tab of the instance in `NEO4J_URI` |

The port is configurable in `.env` (`BACKEND_HOST_PORT`). Plain `http://` to the API is refused.
Your browser warns about the certificate until you trust the development CA (see "Connections use TLS").

## Everyday commands

```bash
# A token for an existing account without its password (development only); paste it into "Authorize".
docker compose exec backend python scripts/dev_token.py admin              # or doctor01, patient07, ...

docker compose --profile test run --rm tests  # tests on a throwaway database, as the app role; each rolls back
docker compose rm -sf test-db                  # stop the test database (it keeps nothing)
docker compose exec backend python scripts/export_openapi.py              # refresh docs/openapi.json
python backend/scripts/requirements_map.py --update-readme                # refresh the table below (stdlib only)
docker compose --profile seed run --rm seed --check                       # what the loaded demo data covers
docker compose logs -f backend
```

The backend reloads on code changes (source is bind-mounted; polling is enabled because
file events don't cross Windows bind mounts).

**Changing the schema:** edit `design/model.py`, then run `cd design && python model.py .`
to regenerate `schema_tables.sql` and `graph_schema.cypher`. Never hand-edit the generated SQL.
Write a migration in `db/migrations` for the online database, and run `docker compose rm -sf
test-db` so the next test run starts from the new schema.

## Project layout

```text
.
├── docker-compose.yml          certs, backend; profiles: workers, seed, test (test-db + tests)
├── .env.example                every setting, no real secrets
├── db/
│   ├── init/20_reference_data.sql  reference data loaded after the schema (retention rules, purposes)
│   ├── init/30_app_role.sql        the API's database role and its grants (RD-009)
│   └── migrations/                 one-off changes for databases that already exist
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
    ├── scripts/                export_openapi, requirements_map, dev_token, dev_certs, seed_synthetic (+ sample_media/)
    └── tests/                  pytest: health, evidence store, remote diagnosis, system (against test-db)
```

## Architecture

```text
client ─HTTPS─▶ api (controllers) ──▶ services ──▶ repositories/postgres ──▶ PostgreSQL (system of record)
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

### Diagnosis records and the access log (RD-001 ... RD-009)

* **Three services (FR v3).** `appointment.modality`, `care_request.modality` and
  `diagnosis.modality` are `Hospital` (at the hospital, no car), `HomeVisit` (the doctor rides in
  the patrol car) or `Remote` (video call). A diagnosis takes the service of its appointment.
  Retention, signing, hashing and the access log apply to all three. The telemedicine rules
  apply to remote diagnoses only: they need the patient's consent (`consent_type` `diagnosis`)
  given before the call, and the identity check is an ID document shown on the video call. Remote
  appointments carry the hospital system's `video_link` (an `https://` link; the database
  refuses one on any other appointment), and remote diagnoses return it. `GET
  /api/patients/{id}/diagnoses` lists diagnoses in time order; `?modality=Remote` gives the course
  spec query "all remote diagnoses in time order".

* **The database enforces the access log.** The API's role `healthcare_app`
  (`db/init/30_app_role.sql`; the tests connect as it) has no SELECT on clinical content (diagnoses, medications, status history, evidence metadata).
  It reads them only through `SECURITY DEFINER` functions (`read_diagnoses`,
  `read_evidence_files`, `open_evidence_file`, `read_status_changes`) that write an
  `access_log` row for every record they return. Triggers log every insert, edit and delete,
  and record each status change in `diagnosis_update`. The role cannot INSERT, UPDATE or
  DELETE `access_log`, so the log is append-only. Workers keep the owner account.
* **Request context.** Each transaction carries who, from where and why
  (`app.user_id`, `app.ip_address`, `app.purpose_code`, set by `core/database.set_audit_context`).
  The read functions refuse to run without a user.
* **Row rules** (`services/clinical_access.py`): patients see only their own records; doctors
  see patients they have an appointment with or have diagnosed. A refused request is logged as
  `denied` and committed before the 403.
* **Consent first** (DM-007): a remote diagnosis needs an active telemedicine consent given
  before the call, and every upload (any service) an active recording consent, for the
  appointment or standing. Hospital and home visits rely on the hospital's normal consent.
* **Evidence files** (`core/storage.py`): type and content checks, SHA-256 of the plaintext,
  AES-256-GCM in 1 MiB chunks under `EVIDENCE_DIR`; every download is decrypted and re-hashed
  first, and a mismatch marks the file `mismatch` (409).

### System requirements (SY-001 ... SY-005)

* **Login and sessions (SY-002).** `POST /api/auth/login` checks the Argon2 hash and returns a
  JWT. Each token has an `auth_session` row, and every request checks that the session is still
  open and the account still active. So logout, a password reset or a deactivation
  (`PATCH /api/users/{id}`) ends the user's sessions at once. Every login, logout and failed
  attempt is written to `auth_log`. Wrong username, wrong password and deactivated account give
  the same 401. After `LOGIN_MAX_FAILURES` failures for one username within
  `LOGIN_LOCKOUT_MINUTES`, further attempts get 429. Roles are checked on every endpoint
  (`x-roles`), and administrators cannot read clinical content.
* **Plan change log (SY-001).** `services/plan_change_service.PlanChangeLog.record(...)` writes
  the trigger, the old and new plan (JSON) and the approver (none = automatic) in the caller's
  transaction. The real-time services call it when they change a plan. The API role cannot
  update or delete the log. Admins read it at `GET /api/plan-changes`.
* **Connections use TLS (SY-003).**
  * The API runs uvicorn with TLS only. Its certificate comes from the one-shot `certs`
    service, which runs `scripts/dev_certs.py`: a development CA and one certificate for
    `backend` (valid for the service name and localhost), stored in the `certs` volume with the
    private key readable only by the backend. The CA's key is discarded after signing, so no
    further certificates can be made with it. The certificate is renewed 30 days before it expires.
  * Supabase: `sslmode=require` unless `POSTGRES_URI` asks for more (`verify-full` with
    Supabase's CA; see "The online databases").
  * Neo4j Aura: `neo4j+s://`, the certificate checked against the system's trusted roots.
  * The throwaway test database is the one plain connection: it holds only test rows and is
    reachable only inside the Compose network.

  To stop the browser warnings, trust the CA once:
  1. Copy it out: `docker compose cp backend:/certs/ca/ca.crt dev-ca.crt`.
  2. Add it to your trusted roots:
     * Windows: `certutil -user -addstore Root dev-ca.crt`
     * macOS: `security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db dev-ca.crt`

  If the `certs` volume is deleted (`docker compose down -v`, which also deletes the evidence
  files), there is a new CA, so trust it again.
* **Time (SY-004).** Every timestamp column is `TIMESTAMPTZ` (a test checks the live schema).
  Supabase runs in Asia/Taipei and the test database in `APP_TIMEZONE`; Neo4j Aura runs in UTC
  and cannot be changed. Naive timestamps in requests are rejected (422). `GET /health` reports
  each database's clock skew against the API server. The backend container uses the host's
  clock, so keep the host's time synchronization (NTP) on.
* **Synthetic data (SY-005).** `docker compose --profile seed run --rm seed` loads a
  reproducible demo dataset (`--seed`, default 42). It covers:
  * one hospital, where all 10 doctors work;
  * 40 patients in four patrol areas of Hsinchu, including minors and one who moved;
  * 10 doctors with slots for 14 days;
  * 5 cars with crew shifts and equipment, one item broken and one expired;
  * overlapping and uncovered patrol schedules;
  * unavailable doctor, car and nurse windows, and conflicting care requests;
  * all three services on the demo day (the next weekday): home visits in every area, hospital
    appointments, and remote appointments with video-call links;
  * about 100 diagnoses of all three services, some 7 years old (expiring within 30 days, or
    already past retention), unsigned and human-trial records;
  * a telemedicine consent before every remote diagnosis, recording consents, one of them withdrawn;
  * encrypted image and video evidence, including patient uploads.

  It needs the database owner in `POSTGRES_URI` and runs in one transaction. It loads only an
  empty database with this branch's schema, and refuses one that already has data. Afterwards it prints the shared password of all accounts (`admin`, `custodian`,
  `doctor01`..`doctor10`, `driver01`.., `nurse01`.., `patient01`..`patient40`) and a coverage
  report (`--check`). Names come from Faker, e-mail addresses use example.org, addresses are
  invented house numbers on real Hsinchu streets, and the media are generated test patterns.
  The graph sync waits for the outbox worker (GFR-004, not implemented yet); until then the
  changes stay queued in `graph_sync_outbox`.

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

  Errors: 401 missing, invalid, expired or logged-out token, 403 wrong role, 404 not found,
  409 conflict (double booking, retention lock, signed record), 422 validation, 429 too many
  failed logins, 501 not implemented, 503 database down (`/health`).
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
* **Auth:** `Authorization: Bearer <JWT>` from `POST /api/auth/login`, valid until
  `expires_at` (`JWT_EXPIRE_MINUTES`) or logout. Each operation lists its roles (`x-roles`)
  and the requirement IDs it serves (`x-requirements`) in the OpenAPI spec. Public endpoints:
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
| GFR-013 | Propose available doctors (on duty, not unavailable, right specialty when one ... | **none** (see below) |
| RD-001 | List all of the patient's diagnoses (filterable by service: hospital, home ... | `/diagnoses/{diagnosis_id}` GET<br>`/diagnoses/{diagnosis_id}/evidence-files` GET<br>`/evidence-files/{evidence_id}` GET<br>`/patients/{patient_id}/diagnoses` GET |
| RD-002 | Provide a page for the doctor to record a diagnosis (hospital, home care visit ... | `/diagnoses` POST<br>`/diagnoses/{diagnosis_id}` PATCH |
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
| RT-012 | Notify a patient when their appointment cannot be kept, because the doctor ... | `/appointments/{appointment_id}` PATCH<br>`/appointments/{appointment_id}/alternatives` GET<br>`/notifications` GET<br>`/notifications/{notification_id}` PATCH |
| RT-013 | The administrator shall be able to view each patrol car's live position and ... | `/patrol-car-positions` GET<br>`/patrol-cars/{patrol_car_id}/position` PUT |
| PAT-001 | Register a new patient or update an existing one, with contact details ... | `/locations` POST<br>`/patients` GET, POST<br>`/patients/{patient_id}` GET, PATCH<br>`/patients/{patient_id}/locations` GET, POST |
| PAT-002 | A patient (or the administrator on their behalf) shall be able to submit a care ... | `/care-requests` GET, POST<br>`/care-requests/{request_id}` GET, PATCH |
| ADM-001 | The administrator shall be able to review the visits of a day and the patrol ... | `/appointments` GET<br>`/appointments/{appointment_id}` GET<br>`/crew-assignments` GET |
| ADM-002 | The administrator shall be able to manage doctors, the hospital, patrol cars ... | `/clinics` GET, POST<br>`/clinics/{clinic_id}` GET, PATCH<br>`/crew-assignments` GET, POST<br>`/crew-assignments/{assignment_id}` DELETE<br>`/crew-members` GET, POST<br>`/crew-members/{crew_member_id}` GET, PATCH<br>`/doctors` GET, POST<br>`/doctors/{doctor_id}` GET, PATCH<br>`/doctors/{doctor_id}/availabilities` GET, POST<br>`/doctors/{doctor_id}/availabilities/{availability_id}` DELETE<br>`/equipment` GET, POST<br>`/equipment/{equipment_id}` GET, PATCH<br>`/patrol-cars` GET, POST<br>`/patrol-cars/{patrol_car_id}` GET, PATCH<br>`/patrol-cars/{patrol_car_id}/equipment` GET, POST<br>`/patrol-cars/{patrol_car_id}/equipment/{car_equipment_id}` PATCH, DELETE<br>`/specialties` GET, POST |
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
| GFR-013 | New in FR v3 (emergency doctor assignment); not in the API contract yet. | The GFR/RT owners; `emergency_alert.assigned_doctor_id` is not in the schema yet. |
| SY-005 | Synthetic data loading is a script. | `backend/scripts/seed_synthetic.py` (Compose service `seed`). |
| DM-007 (sharing), RD-009 (`copy`) | The requirements never define a sharing/export feature, so no endpoint shares or copies a record. A `sharing` consent can be recorded and checked, but nothing uses it yet. | Needs a requirement first, e.g. `POST /diagnoses/{id}/exports`. |
| SY-003 | TLS is infrastructure; only the evidence download is an endpoint. | `docker-compose.yml` (`certs` service, uvicorn `--ssl-*`), `scripts/dev_certs.py`, `core/config.py` (`sslmode=require` to Supabase), `neo4j+s://` to Neo4j Aura. Production needs a certificate from a real CA. |
| DM-009 (restore) | The tested restore procedure is a script plus documentation. | `workers/jobs/backup.py` notes; restore script to be written. |
| RT-011, RT-012 (push) | Notifications are pull-only (`GET /notifications`). Push (WebSocket/SSE) is not specified. | Add later if the demo needs it. |

## Known schema gaps

The schema gaps found while loading schema v2 (destroying a diagnosis that has evidence, the
outbox losing keys on delete, the road network import, ...) are listed, with the ones fixed so
far, in
[`design/database_design.md`, section 5](design/database_design.md#5-open-points-for-the-team).
Their effect on each requirement is summarised in the "Design status" section of
[`docs/functional_requirements_v3.md`](docs/functional_requirements_v3.md#design-status-checked-2026-11-27).

## Notes

* **Synthetic data only.** Never load real patients, real national IDs, or images or videos
  of real people. Evidence files and backups live in Docker volumes and are git-ignored. The
  only media in the repository are the generated test patterns in `backend/scripts/sample_media`.
* **Backups:** the backup job will need a PostgreSQL 16 `pg_dump` (Debian's default client
  is 15). Add the PGDG apt repository to the image, or run the job from the database image.

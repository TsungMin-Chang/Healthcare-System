-- The application database role: what the API may do in PostgreSQL (RD-001, RD-009).
--
-- Load it after the schema and the reference data (the Compose `test-db` service does so on every
-- start, and the tests connect as this role). The API should connect as this role; the owner
-- account is kept for schema changes, the seed, the outbox worker and the scheduled jobs.
--
--   * No SELECT on clinical content. Diagnoses, medications, status history and evidence metadata
--     are read only through the logged SECURITY DEFINER functions in schema_tables.sql, so a
--     clinical read without an access_log row is impossible. The role sees only the id and
--     ownership columns it needs for access checks, and the records-management metadata (DM-002 ...
--     DM-005): created_at, signature_type, record_hash, retention_until and the file hash. Where a
--     file is stored and its key come only from open_evidence_file (logged download) or
--     evidence_storage (integrity check and destruction); signing goes through sign_diagnosis.
--   * Append-only logs: no UPDATE or DELETE on access_log, auth_log, destruction_log,
--     plan_change_log, backup_log and notice_ack. access_log rows come only from the logging
--     functions and triggers; diagnosis_update rows only from the status trigger.
--   * Consents are never deleted; withdrawal sets withdrawn_at (RD-006).
--
-- Idempotent, so it can be applied to an existing database, as the owner, from the project folder
-- (POSTGRES_APP_USER defaults to healthcare_app; POSTGRES_APP_PASSWORD is required):
--   POSTGRES_APP_PASSWORD=<password> psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/init/30_app_role.sql

\set ON_ERROR_STOP on
\getenv app_user POSTGRES_APP_USER
\getenv app_password POSTGRES_APP_PASSWORD
\if :{?app_user}
\else
  \set app_user healthcare_app
\endif
\if :{?app_password}
\else
  DO $$ BEGIN RAISE EXCEPTION 'POSTGRES_APP_PASSWORD is not set'; END $$;
\endif

SELECT format('CREATE ROLE %I LOGIN', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user') \gexec
ALTER ROLE :"app_user" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD :'app_password';

GRANT CONNECT ON DATABASE :"DBNAME" TO :"app_user";
GRANT USAGE ON SCHEMA public TO :"app_user";

-- Everything that is not clinical content or a log: full read and write.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";
-- Tables created later by this owner (e.g. the osm2pgrouting road network) get the same.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";

-- ---------------------------------------------------------------- clinical tables
REVOKE ALL ON diagnosis, diagnosis_medication, diagnosis_update, evidence_file FROM :"app_user";

-- diagnosed_at: the graph sync's TREATED dates (outbox_sync.py), which Neo4j holds anyway; no clinical content.
-- created_at, signature_type, record_hash, retention_until: the unsigned list, retention and destruction (DM-002 ... DM-005).
GRANT SELECT (diagnosis_id, patient_id, doctor_id, appointment_id, modality, diagnosed_at, signed_at,
              created_at, signature_type, record_hash, retention_until) ON diagnosis TO :"app_user";
GRANT INSERT (patient_id, doctor_id, appointment_id, modality, diagnosed_at, symptoms, icd10_code, disease_name,
              summary, treatment, identity_check_method, is_human_trial) ON diagnosis TO :"app_user";
GRANT UPDATE (symptoms, icd10_code, disease_name, summary, treatment, status, record_hash, signature_type,
              doctor_signature, signed_at, updated_at) ON diagnosis TO :"app_user";
GRANT DELETE ON diagnosis TO :"app_user";  -- DM-004: blocked before retention_until, and logged

GRANT SELECT (evidence_id, diagnosis_id, appointment_id, uploaded_by, file_type, deleted_at,
              sha256, retention_until) ON evidence_file TO :"app_user";  -- DM-002, DM-004: hash and retention, not the file
GRANT INSERT (diagnosis_id, appointment_id, uploaded_by, file_type, storage_uri, sha256, size_bytes, mime_type,
              captured_at, encryption_key_id) ON evidence_file TO :"app_user";
GRANT UPDATE (diagnosis_id, integrity_status, last_verified_at, deleted_at, updated_at) ON evidence_file TO :"app_user";
GRANT DELETE ON evidence_file TO :"app_user";

-- Medications and status history: only through set_diagnosis_medications / read_diagnoses and the
-- status trigger / read_status_changes.

-- ---------------------------------------------------------------- append-only logs and consents
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON access_log FROM :"app_user";
REVOKE UPDATE, DELETE, TRUNCATE ON auth_log, destruction_log, plan_change_log, backup_log, notice_ack FROM :"app_user";
REVOKE DELETE, TRUNCATE ON consent FROM :"app_user";

-- ---------------------------------------------------------------- logged functions
GRANT EXECUTE ON FUNCTION read_diagnoses(INT, INT, TEXT, TEXT), read_evidence_files(INT[], INT, INT),
  open_evidence_file(INT), read_status_changes(INT), log_denied_access(TEXT, INT, INT),
  set_diagnosis_medications(INT, JSONB), sign_diagnosis(INT, TEXT, TEXT), evidence_storage(INT[]) TO :"app_user";

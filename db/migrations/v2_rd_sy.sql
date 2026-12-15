-- RD and SY (FR v4) on an existing v2 database, such as the team's shared Supabase.
-- A new database gets all of this from design/schema_tables.sql. Apply it once, as the database owner,
-- after the other migrations, then load the reference data (it adds the DM-006 processing purposes the
-- RD code writes into consents and the access log):
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/migrations/v2_video_link_evidence_retention.sql
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/migrations/v2_rd_sy.sql
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/init/20_reference_data.sql
-- (Run v2_video_link_evidence_retention.sql again even if it was applied before 2026-12-15: its evidence
-- retention trigger changed. All three files can be run again; they change nothing the second time.)
--
-- Adds:
-- * SY-002: auth_session. Logins are sessions that logout and deactivation end; without this table
--   no one can log in.
-- * RD-006: consent.proof (the signature, the text agreed to, or a reference to the recording or scan).
--   Existing consents get a placeholder that says they were recorded before proofs were stored.
-- * RD-001, RD-005, RD-007, RD-009: the logged read functions, and the triggers that log every change
--   to a diagnosis or evidence file and keep the status history.
-- * Indexes for the access log, consents, the login log and open sessions.
-- The API's own database role (db/init/30_app_role.sql, RD-009) is a separate, optional step.
BEGIN;

-- ---------------------------------------------------------------- SY-002 sessions
CREATE TABLE IF NOT EXISTS auth_session (
  session_id TEXT PRIMARY KEY,
  user_id INT NOT NULL REFERENCES app_user,
  issued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  ip_address INET,
  revoked_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (expires_at > issued_at)
);

-- ---------------------------------------------------------------- RD-006 consent proof
ALTER TABLE consent ADD COLUMN IF NOT EXISTS proof TEXT;
UPDATE consent SET proof = 'Not stored: consent recorded before proofs were kept (migration v2_rd_sy.sql)'
 WHERE proof IS NULL;
ALTER TABLE consent ALTER COLUMN proof SET NOT NULL;

-- ---------------------------------------------------------------- indexes (names as a new database gets them)
CREATE INDEX IF NOT EXISTS access_log_user_id_accessed_at_idx ON access_log (user_id, accessed_at);
CREATE INDEX IF NOT EXISTS access_log_accessed_at_idx ON access_log (accessed_at);
CREATE INDEX IF NOT EXISTS consent_patient_id_consent_type_idx ON consent (patient_id, consent_type);
CREATE INDEX IF NOT EXISTS auth_log_username_at_idx ON auth_log (username, at);
CREATE INDEX IF NOT EXISTS auth_session_user_id_idx ON auth_session (user_id) WHERE revoked_at IS NULL;

-- ---------------------------------------------------------------- clinical access log (RD-001, RD-005, RD-007, RD-009)
-- The application role has no SELECT on clinical content (db/init/30_app_role.sql): diagnoses,
-- medications, status history and evidence metadata are read only through the functions below,
-- which log each record they return. Writes are logged by triggers. Both take the request context
-- that the backend sets per transaction with set_config(name, value, true):
--   app.user_id       the app_user acting (required for reads and status changes)
--   app.ip_address    where the request came from
--   app.purpose_code  the processing purpose (DM-006)
--   app.status_note   the note stored with a status change (RD-005)
CREATE OR REPLACE FUNCTION app_setting(name TEXT) RETURNS TEXT LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.' || name, true), '')
$$;

CREATE OR REPLACE FUNCTION app_user_required() RETURNS INT LANGUAGE plpgsql STABLE AS $$
BEGIN
  IF app_setting('user_id') IS NULL THEN
    RAISE EXCEPTION 'app.user_id is not set: clinical records are read and changed only on behalf of a user (RD-009)'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN app_setting('user_id')::int;
END $$;

-- One access_log row. A repeat of the same user, record, action and outcome in the same transaction
-- (accessed_at = now() is the transaction start) is skipped, so a request logs each record once.
CREATE OR REPLACE FUNCTION append_access_log(p_action TEXT, p_outcome TEXT, p_diagnosis_id INT, p_evidence_id INT)
RETURNS VOID LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  INSERT INTO access_log (user_id, diagnosis_id, evidence_id, action, outcome, purpose_code, ip_address)
  SELECT app_setting('user_id')::int, p_diagnosis_id, p_evidence_id, p_action, p_outcome,
         app_setting('purpose_code'), app_setting('ip_address')::inet
  WHERE NOT EXISTS (
    SELECT 1 FROM access_log l
    WHERE l.accessed_at = now() AND l.action = p_action AND l.outcome = p_outcome
      AND l.user_id IS NOT DISTINCT FROM app_setting('user_id')::int
      AND l.diagnosis_id IS NOT DISTINCT FROM p_diagnosis_id
      AND l.evidence_id IS NOT DISTINCT FROM p_evidence_id)
$$;

-- Denied attempts (RD-009). The backend commits this before answering 403.
CREATE OR REPLACE FUNCTION log_denied_access(p_action TEXT, p_diagnosis_id INT, p_evidence_id INT)
RETURNS VOID LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT append_access_log(p_action, 'denied', p_diagnosis_id, p_evidence_id)
$$;

-- RD-001 / RD-007: a patient's diagnoses (or one diagnosis) in time order, optionally of one service
-- (Hospital, Offline, Remote; Remote alone is the course spec query), with doctor and medication.
-- Each returned diagnosis is logged as a 'view' in the same statement.
CREATE OR REPLACE FUNCTION read_diagnoses(p_patient_id INT, p_diagnosis_id INT DEFAULT NULL,
                                          p_modality TEXT DEFAULT NULL, p_status TEXT DEFAULT NULL)
RETURNS TABLE (diagnosis_id INT, patient_id INT, doctor_id INT, doctor_name TEXT, specialty_code TEXT,
               appointment_id INT, modality TEXT, diagnosed_at TIMESTAMPTZ, identity_check_method TEXT,
               symptoms TEXT, icd10_code TEXT, disease_name TEXT, summary TEXT, treatment TEXT, medications JSONB,
               status TEXT, signature_type TEXT, signed_at TIMESTAMPTZ, is_human_trial BOOLEAN,
               retention_until DATE, created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH r AS (
    SELECT d.diagnosis_id, d.patient_id, d.doctor_id, doc.full_name, doc.specialty_code, d.appointment_id,
           d.modality, d.diagnosed_at, d.identity_check_method, d.symptoms, d.icd10_code, d.disease_name,
           d.summary, d.treatment,
           coalesce((SELECT jsonb_agg(jsonb_build_object('medication_id', m.medication_id, 'drug_name', m.drug_name,
                                        'dose', m.dose, 'frequency', m.frequency, 'duration_days', m.duration_days)
                                      ORDER BY m.medication_id)
                     FROM diagnosis_medication m WHERE m.diagnosis_id = d.diagnosis_id), '[]'::jsonb),
           d.status, d.signature_type, d.signed_at, d.is_human_trial, d.retention_until, d.created_at, d.updated_at
    FROM diagnosis d JOIN doctor doc ON doc.doctor_id = d.doctor_id
    WHERE (p_patient_id IS NOT NULL OR p_diagnosis_id IS NOT NULL)
      AND (p_patient_id IS NULL OR d.patient_id = p_patient_id)
      AND (p_diagnosis_id IS NULL OR d.diagnosis_id = p_diagnosis_id)
      AND (p_modality IS NULL OR d.modality = p_modality)
      AND (p_status IS NULL OR d.status = p_status)
  ), logged AS (
    INSERT INTO access_log (user_id, diagnosis_id, action, outcome, purpose_code, ip_address)
    SELECT app_user_required(), r.diagnosis_id, 'view', 'allowed', app_setting('purpose_code'),
           app_setting('ip_address')::inet
    FROM r
    WHERE NOT EXISTS (SELECT 1 FROM access_log l
                      WHERE l.accessed_at = now() AND l.diagnosis_id = r.diagnosis_id AND l.evidence_id IS NULL
                        AND l.action = 'view' AND l.outcome = 'allowed' AND l.user_id = app_user_required())
  )
  SELECT * FROM r ORDER BY r.diagnosed_at, r.diagnosis_id
$$;

-- RD-001 / RD-003 / RD-008: evidence metadata (never the storage path or key), each file logged as a 'view'.
CREATE OR REPLACE FUNCTION read_evidence_files(p_diagnosis_ids INT[] DEFAULT NULL, p_appointment_id INT DEFAULT NULL,
                                               p_evidence_id INT DEFAULT NULL)
RETURNS TABLE (evidence_id INT, diagnosis_id INT, appointment_id INT, uploaded_by INT, file_type TEXT,
               mime_type TEXT, size_bytes BIGINT, sha256 TEXT, captured_at TIMESTAMPTZ, stored_at TIMESTAMPTZ,
               integrity_status TEXT, last_verified_at TIMESTAMPTZ, retention_until DATE, deleted BOOLEAN)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH r AS (
    SELECT e.evidence_id, e.diagnosis_id, e.appointment_id, e.uploaded_by, e.file_type, e.mime_type, e.size_bytes,
           e.sha256::text, e.captured_at, e.stored_at, e.integrity_status, e.last_verified_at, e.retention_until,
           e.deleted_at IS NOT NULL
    FROM evidence_file e
    WHERE num_nonnulls(p_diagnosis_ids, p_appointment_id, p_evidence_id) > 0
      AND (p_diagnosis_ids IS NULL OR e.diagnosis_id = ANY (p_diagnosis_ids))
      AND (p_appointment_id IS NULL OR e.appointment_id = p_appointment_id)
      AND (p_evidence_id IS NULL OR e.evidence_id = p_evidence_id)
  ), logged AS (
    INSERT INTO access_log (user_id, diagnosis_id, evidence_id, action, outcome, purpose_code, ip_address)
    SELECT app_user_required(), r.diagnosis_id, r.evidence_id, 'view', 'allowed', app_setting('purpose_code'),
           app_setting('ip_address')::inet
    FROM r
    WHERE NOT EXISTS (SELECT 1 FROM access_log l
                      WHERE l.accessed_at = now() AND l.evidence_id = r.evidence_id
                        AND l.action = 'view' AND l.outcome = 'allowed' AND l.user_id = app_user_required())
  )
  SELECT * FROM r ORDER BY r.captured_at, r.evidence_id
$$;

-- RD-009 / DM-011: where a file is stored and which key encrypts it; every call is logged as a 'download'.
CREATE OR REPLACE FUNCTION open_evidence_file(p_evidence_id INT)
RETURNS TABLE (evidence_id INT, diagnosis_id INT, storage_uri TEXT, encryption_key_id TEXT, sha256 TEXT,
               mime_type TEXT, file_type TEXT)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH r AS (
    SELECT e.evidence_id, e.diagnosis_id, e.storage_uri, e.encryption_key_id, e.sha256::text, e.mime_type, e.file_type
    FROM evidence_file e WHERE e.evidence_id = p_evidence_id AND e.deleted_at IS NULL
  ), logged AS (
    INSERT INTO access_log (user_id, diagnosis_id, evidence_id, action, outcome, purpose_code, ip_address)
    SELECT app_user_required(), r.diagnosis_id, r.evidence_id, 'download', 'allowed', app_setting('purpose_code'),
           app_setting('ip_address')::inet
    FROM r
  )
  SELECT * FROM r
$$;

-- RD-005: the status history of a diagnosis, logged as a 'view' of the diagnosis.
CREATE OR REPLACE FUNCTION read_status_changes(p_diagnosis_id INT) RETURNS SETOF diagnosis_update
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM diagnosis d WHERE d.diagnosis_id = p_diagnosis_id) THEN
    PERFORM app_user_required();
    PERFORM append_access_log('view', 'allowed', p_diagnosis_id, NULL);
  END IF;
  RETURN QUERY SELECT u.* FROM diagnosis_update u WHERE u.diagnosis_id = p_diagnosis_id
               ORDER BY u.changed_at, u.update_id;
END $$;

-- RD-002: replace the medication list. The application cannot write diagnosis_medication directly;
-- touching diagnosis.updated_at logs the change as an edit of the diagnosis. Signed records are final (DM-005).
CREATE OR REPLACE FUNCTION set_diagnosis_medications(p_diagnosis_id INT, p_medications JSONB)
RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM app_user_required();
  IF NOT EXISTS (SELECT 1 FROM diagnosis d WHERE d.diagnosis_id = p_diagnosis_id) THEN
    RAISE EXCEPTION 'diagnosis % does not exist', p_diagnosis_id USING ERRCODE = 'no_data_found';
  END IF;
  IF EXISTS (SELECT 1 FROM diagnosis d WHERE d.diagnosis_id = p_diagnosis_id AND d.signed_at IS NOT NULL) THEN
    RAISE EXCEPTION 'diagnosis % is signed and cannot be changed', p_diagnosis_id USING ERRCODE = 'check_violation';
  END IF;
  DELETE FROM diagnosis_medication m WHERE m.diagnosis_id = p_diagnosis_id;
  INSERT INTO diagnosis_medication (diagnosis_id, drug_name, dose, frequency, duration_days)
  SELECT p_diagnosis_id, x.drug_name, x.dose, x.frequency, x.duration_days
  FROM jsonb_to_recordset(coalesce(p_medications, '[]'::jsonb))
       AS x(drug_name TEXT, dose TEXT, frequency TEXT, duration_days INT);
  UPDATE diagnosis d SET updated_at = now() WHERE d.diagnosis_id = p_diagnosis_id;
END $$;

-- RD-009: every change to a diagnosis or evidence file is logged, whoever makes it.
CREATE OR REPLACE FUNCTION log_diagnosis_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN PERFORM append_access_log('delete', 'allowed', OLD.diagnosis_id, NULL);
  ELSE PERFORM append_access_log('edit', 'allowed', NEW.diagnosis_id, NULL);
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS diagnosis_access_log ON diagnosis;
CREATE TRIGGER diagnosis_access_log AFTER INSERT OR UPDATE OR DELETE ON diagnosis
  FOR EACH ROW EXECUTE FUNCTION log_diagnosis_change();

-- Uploads, edits and deletions (including the soft delete) of evidence files. Integrity checks
-- (integrity_status, last_verified_at) are not edits and are not logged.
CREATE OR REPLACE FUNCTION log_evidence_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM append_access_log('upload', 'allowed', NEW.diagnosis_id, NEW.evidence_id);
  ELSIF TG_OP = 'DELETE' THEN
    PERFORM append_access_log('delete', 'allowed', OLD.diagnosis_id, OLD.evidence_id);
  ELSIF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
    PERFORM append_access_log('delete', 'allowed', NEW.diagnosis_id, NEW.evidence_id);
  ELSIF to_jsonb(OLD) - '{integrity_status,last_verified_at,updated_at}'::text[]
        IS DISTINCT FROM to_jsonb(NEW) - '{integrity_status,last_verified_at,updated_at}'::text[] THEN
    PERFORM append_access_log('edit', 'allowed', NEW.diagnosis_id, NEW.evidence_id);
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS evidence_access_log ON evidence_file;
CREATE TRIGGER evidence_access_log AFTER INSERT OR UPDATE OR DELETE ON evidence_file
  FOR EACH ROW EXECUTE FUNCTION log_evidence_change();

-- RD-005: every status change leaves a diagnosis_update row in the same transaction.
CREATE OR REPLACE FUNCTION record_status_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  INSERT INTO diagnosis_update (diagnosis_id, updated_by, previous_status, new_status, notes)
  VALUES (NEW.diagnosis_id, app_user_required(), OLD.status, NEW.status, app_setting('status_note'));
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS diagnosis_status_history ON diagnosis;
CREATE TRIGGER diagnosis_status_history AFTER UPDATE OF status ON diagnosis
  FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION record_status_change();

-- DM-007: the newest active consent of a type for a patient, scoped to the appointment or standing
-- (appointment_id NULL). Returns the consent_id, or NULL when there is none.
CREATE OR REPLACE FUNCTION has_consent(p_patient_id INT, p_appointment_id INT, p_consent_type TEXT)
RETURNS INT LANGUAGE sql STABLE AS $$
  SELECT c.consent_id FROM consent c
  WHERE c.patient_id = p_patient_id AND c.consent_type = p_consent_type
    AND c.withdrawn_at IS NULL AND c.given_at <= now()
    AND (c.appointment_id IS NULL OR c.appointment_id = p_appointment_id)
  ORDER BY c.given_at DESC, c.consent_id DESC
  LIMIT 1
$$;

-- Only the application role may call the logged functions (granted in db/init/30_app_role.sql).
REVOKE EXECUTE ON FUNCTION append_access_log(TEXT, TEXT, INT, INT), log_denied_access(TEXT, INT, INT),
  read_diagnoses(INT, INT, TEXT, TEXT), read_evidence_files(INT[], INT, INT), open_evidence_file(INT),
  read_status_changes(INT), set_diagnosis_medications(INT, JSONB) FROM PUBLIC;

COMMIT;

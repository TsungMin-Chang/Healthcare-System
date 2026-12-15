-- Diagnosis management (DM-004, DM-005, DM-010) on an existing v2 database, such as the team's shared
-- Supabase. A new database gets this from design/schema_tables.sql. Apply it once, as the database owner,
-- after v2_rd_sy.sql, then load the reference data again (it adds privacy notice v1 when it is missing):
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/migrations/v2_dm_records.sql
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/init/20_reference_data.sql
-- Both can be run again; they change nothing the second time.
--
-- Adds two functions that the records-management endpoints call:
-- * sign_diagnosis: DM-005 signatures (the record hash covers clinical columns).
-- * evidence_storage: where evidence files are stored, for the DM-010 integrity check and DM-004
--   destruction.
-- If the database has the API's role (db/init/30_app_role.sql, RD-009), run that file again too: it
-- grants these functions and the records-management columns to the role.
BEGIN;

-- DM-005: sign a diagnosis. The record hash covers the clinical columns, which the application role
-- may not read, so it is computed here (in UTC, so the same record always gives the same hash). The
-- update is logged as an 'edit' by the diagnosis_access_log trigger, on behalf of app.user_id.
CREATE OR REPLACE FUNCTION sign_diagnosis(p_diagnosis_id INT, p_signature_type TEXT, p_signature TEXT)
RETURNS TABLE (diagnosis_id INT, record_hash TEXT, signature_type TEXT, signed_at TIMESTAMPTZ)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp SET timezone = 'UTC' AS $$
  UPDATE diagnosis d
  SET record_hash = encode(sha256(convert_to(concat_ws('|', d.diagnosis_id, d.patient_id, d.doctor_id,
        d.appointment_id, d.modality, d.diagnosed_at, d.symptoms, d.icd10_code, d.disease_name, d.summary,
        d.treatment, d.status, d.identity_check_method), 'UTF8')), 'hex'),
      signature_type = p_signature_type, doctor_signature = p_signature, signed_at = now(), updated_at = now()
  WHERE d.diagnosis_id = p_diagnosis_id AND app_user_required() IS NOT NULL
  RETURNING d.diagnosis_id, d.record_hash::text, d.signature_type, d.signed_at
$$;

-- DM-004 / DM-010: where evidence files are stored, for the integrity check and for destruction only.
-- They serve no content, so nothing is logged; downloads go through open_evidence_file, which logs them.
CREATE OR REPLACE FUNCTION evidence_storage(p_evidence_ids INT[])
RETURNS TABLE (evidence_id INT, storage_uri TEXT, encryption_key_id TEXT, sha256 TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT e.evidence_id, e.storage_uri, e.encryption_key_id, e.sha256::text
  FROM evidence_file e WHERE e.evidence_id = ANY (p_evidence_ids)
$$;

REVOKE EXECUTE ON FUNCTION sign_diagnosis(INT, TEXT, TEXT), evidence_storage(INT[]) FROM PUBLIC;

COMMIT;

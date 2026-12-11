-- FR v3 (2026-12-08) on an existing database: three services and the remote video-call link.
-- New databases get all of this from design/schema_tables.sql. Apply it once to an older one, as the
-- database owner, from the project folder (on the team's shared Supabase only once the team agrees:
-- code that still writes 'Offline' stops working):
--
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/migrations/v3_services_video_link.sql
--
-- * care_request, appointment and diagnosis: modality Hospital / HomeVisit / Remote. Existing home
--   visits ('Offline') become 'HomeVisit'; this also accepts a database that already allows 'Hospital'.
-- * appointment.video_link: the hospital system's video-call link, set only on Remote appointments
--   (PAT-002, RD-002). Existing appointments get none; PAT-002 sets it when it books.
-- * read_diagnoses (RD-001): plain time order; it used to list remote diagnoses first.
--
-- Safe to run twice. Appointment changes reach Neo4j through the outbox as usual.
-- Renaming the code value is not a clinical edit, so it is not written to access_log: the
-- diagnosis_access_log trigger is switched off for this transaction only.
BEGIN;

DO $$
DECLARE
    t   TEXT;
    con TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['care_request', 'appointment', 'diagnosis'] LOOP
        -- drop the existing CHECK on modality, whatever it is called (PostgreSQL prints IN as = ANY)
        FOR con IN
            SELECT c.conname FROM pg_constraint AS c
             WHERE c.conrelid = t::regclass AND c.contype = 'c'
               AND pg_get_constraintdef(c.oid) LIKE '%modality%'
               AND pg_get_constraintdef(c.oid) NOT LIKE '%video_link%'
        LOOP
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', t, con);
        END LOOP;
    END LOOP;
END $$;

ALTER TABLE diagnosis DISABLE TRIGGER diagnosis_access_log;
UPDATE care_request SET modality = 'HomeVisit' WHERE modality = 'Offline';
UPDATE appointment  SET modality = 'HomeVisit' WHERE modality = 'Offline';
UPDATE diagnosis    SET modality = 'HomeVisit' WHERE modality = 'Offline';
ALTER TABLE diagnosis ENABLE TRIGGER diagnosis_access_log;

ALTER TABLE care_request ADD CONSTRAINT care_request_modality_check CHECK (modality IN ('Hospital','HomeVisit','Remote'));
ALTER TABLE appointment  ADD CONSTRAINT appointment_modality_check  CHECK (modality IN ('Hospital','HomeVisit','Remote'));
ALTER TABLE diagnosis    ADD CONSTRAINT diagnosis_modality_check    CHECK (modality IN ('Hospital','HomeVisit','Remote'));

ALTER TABLE appointment ADD COLUMN IF NOT EXISTS video_link TEXT;
ALTER TABLE appointment DROP CONSTRAINT IF EXISTS appointment_video_link_check;
ALTER TABLE appointment ADD CONSTRAINT appointment_video_link_check
    CHECK (video_link IS NULL OR (modality = 'Remote' AND video_link ~ '^https://'));

-- RD-001 / RD-007: same signature and result as before, so the application role keeps EXECUTE.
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

COMMIT;

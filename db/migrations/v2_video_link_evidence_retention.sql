-- v3 schema changes still missing on the v2-based database (FR v4 "v3 schema changes"):
--   psql -v ON_ERROR_STOP=1 -f db/migrations/v2_video_link_evidence_retention.sql
-- New volumes get the same from design/schema_tables.sql. Only adds things; safe to run twice.
--
-- * PAT-002 / GFR-011: appointment.video_link, the video-call link from the hospital system for a
--   remote appointment (the system stores and shows it; it does not run video calls itself).
-- * DM-001 / DM-002 / DM-012: evidence files get their retention date from the image/video rule
--   (trigger evidence_retention), counted from `stored_at`, like diagnoses already do. Existing rows are
--   recomputed once.
-- * DM-004: destroying a diagnosis also removes its evidence rows (ON DELETE CASCADE) instead of
--   failing. The DM-003 guard still blocks deleting any evidence file whose retention has not ended.
BEGIN;

ALTER TABLE appointment ADD COLUMN IF NOT EXISTS video_link TEXT;
ALTER TABLE appointment DROP CONSTRAINT IF EXISTS appointment_video_link_remote_check;
ALTER TABLE appointment ADD CONSTRAINT appointment_video_link_remote_check
    CHECK (modality = 'Remote' OR video_link IS NULL);
ALTER TABLE appointment DROP CONSTRAINT IF EXISTS appointment_video_link_https_check;
ALTER TABLE appointment ADD CONSTRAINT appointment_video_link_https_check
    CHECK (video_link IS NULL OR video_link ~ '^https://');

-- Same function and trigger as design/schema_tables.sql: the rule for the file type, counted from when the
-- file was stored; human-trial evidence has no end date. SECURITY DEFINER: the application role
-- (db/init/30_app_role.sql) cannot read diagnosis.is_human_trial.
CREATE OR REPLACE FUNCTION set_evidence_retention() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE pid INT; trial BOOLEAN;
BEGIN
  SELECT coalesce(d.patient_id, a.patient_id), coalesce(d.is_human_trial, false) INTO pid, trial
  FROM (SELECT 1) one
  LEFT JOIN diagnosis d ON d.diagnosis_id = NEW.diagnosis_id
  LEFT JOIN appointment a ON a.appointment_id = NEW.appointment_id;
  IF trial THEN NEW.retention_until := NULL;
  ELSE NEW.retention_until := retention_date(NEW.file_type, coalesce(NEW.stored_at, now())::date,
         (SELECT birth_date FROM patient WHERE patient_id = pid));
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS evidence_retention ON evidence_file;
CREATE TRIGGER evidence_retention BEFORE INSERT OR UPDATE OF diagnosis_id, appointment_id, file_type ON evidence_file
  FOR EACH ROW EXECUTE FUNCTION set_evidence_retention();

-- recompute the date of existing evidence files once (fires the trigger; same rule the seed used)
UPDATE evidence_file SET file_type = file_type;

-- DM-004: replace the foreign key on evidence_file.diagnosis_id, whatever it is called
DO $$
DECLARE con TEXT;
BEGIN
  FOR con IN
    SELECT c.conname FROM pg_constraint AS c
      JOIN pg_attribute AS a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
     WHERE c.conrelid = 'evidence_file'::regclass AND c.contype = 'f' AND a.attname = 'diagnosis_id'
  LOOP
    EXECUTE format('ALTER TABLE evidence_file DROP CONSTRAINT %I', con);
  END LOOP;
END $$;
ALTER TABLE evidence_file ADD CONSTRAINT evidence_file_diagnosis_id_fkey
    FOREIGN KEY (diagnosis_id) REFERENCES diagnosis ON DELETE CASCADE;

COMMIT;

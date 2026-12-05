-- Reference data the application needs before it can run (not demo data).
--
-- PostgreSQL runs this once, right after 10_schema_tables.sql, when the data volume is empty.
-- Every statement is idempotent, so it can also be applied to an existing database:
--   docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/20_reference_data.sql'
-- Synthetic demo data (patients, doctors, appointments, ...) belongs in backend/scripts/seed_synthetic.py.

-- ---------------------------------------------------------------- retention rules (DM-001, DM-012)
-- Read by retention_date() and the diagnosis_retention trigger:
--   retention_until = max(created + min_years, birth_date + 18 + years_after_majority)
-- Without a 'diagnosis' row, every non-trial diagnosis insert fails the CHECK on retention_until.
--
-- Medical Care Act Art. 70: keep records at least 7 years; for minors, at least 7 years after
-- they come of age. DM-012: image and video evidence default to the same rule.
--
-- effective_from is far in the past so every record, including back-dated synthetic ones, finds
-- a rule. To change a rule (e.g. once MOHW finalises the video rule), insert a new row with a later
-- effective_from rather than editing these: records keep the rule in force when they were created.
INSERT INTO retention_rule (record_kind, min_years, years_after_majority, basis, effective_from) VALUES
  ('diagnosis', 7, 7, 'Medical Care Act Art. 70', DATE '1900-01-01'),
  ('image',     7, 7, 'Medical Care Act Art. 70 (DM-012 default: same as diagnosis records)', DATE '1900-01-01'),
  ('video',     7, 7, 'Medical Care Act Art. 70 (DM-012 default until the 2026 MOHW video rule is final)', DATE '1900-01-01')
ON CONFLICT (record_kind, effective_from) DO NOTHING;

-- ---------------------------------------------------------------- processing purposes (DM-006)
-- One row per type of sensitive data processing, with its lawful basis under the PDPA.
-- consent.purpose_code and access_log.purpose_code reference these codes (FK), so they must
-- exist before any consent is recorded. Add new purposes with POST /processing-purposes.
INSERT INTO processing_purpose (purpose_code, description, lawful_basis) VALUES
  ('clinical_record', 'Create and keep the clinical record of a remote or in-person diagnosis',
   'PDPA Art. 6(1)(1): records required by law (Medical Care Act Arts. 67 and 70)'),
  ('recording', 'Record video consultations and store images or videos as evidence',
   'PDPA Art. 6(1)(6): written consent of the patient or guardian'),
  ('sharing', 'Share diagnosis records or evidence with another doctor or institution',
   'PDPA Art. 6(1)(6): written consent of the patient or guardian'),
  ('statistics', 'De-identified statistics on medical care and public health',
   'PDPA Art. 6(1)(4): statistics or research where no patient can be identified')
ON CONFLICT (purpose_code) DO NOTHING;

-- ---------------------------------------------------------------- privacy notice (DM-008)
-- Version 1 of the privacy notice shown before any personal or medical data is collected.
-- Patients acknowledge a version in notice_ack, and PAT-001 registration requires that.
-- Never edit a published version: publish a new one (POST /privacy-notices), so every
-- acknowledgement still points to the exact text the patient saw.
INSERT INTO privacy_notice (notice_version, body) VALUES
  (1, 'Purpose: we collect your personal and medical data to provide home and remote medical care, '
      'keep your clinical record, and coordinate patrol car visits. '
      'Data categories: identity and contact details, guardian details, home location, diagnoses, '
      'prescriptions, and image or video evidence. '
      'Use: only authorized doctors, crew and staff can see your data, and only for these purposes '
      'or others you consent to. '
      'Retention: clinical records are kept at least 7 years (for minors, at least 7 years after '
      'they come of age), as required by the Medical Care Act Art. 70. '
      'Your rights (PDPA Art. 3): you may ask to see, copy, correct, stop the processing of, or '
      'delete your data, and you may withdraw your consent at any time.')
ON CONFLICT (notice_version) DO NOTHING;

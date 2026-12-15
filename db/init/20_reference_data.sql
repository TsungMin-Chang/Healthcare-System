-- Reference data the application needs before it can run (not demo data).
--
-- Load it right after design/schema_tables.sql (the Compose `test-db` service does so on every
-- start). Every statement is idempotent, so it can also be applied to an existing database, as the
-- owner, from the project folder:
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/init/20_reference_data.sql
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
-- Every consent and every access_log row names one of these (foreign keys). The backend uses
-- clinical_record for doctors, patient_access for patients reading their own records and
-- records_management for the custodian. The lawful bases still need checking against the Chinese
-- text of the Personal Data Protection Act (PDPA) by a teammate who reads it.
INSERT INTO processing_purpose (purpose_code, description, lawful_basis) VALUES
  ('clinical_record',    'Keeping and using medical records to treat the patient',
                         'PDPA Art. 6(1)(1): required by law (Medical Care Act Arts. 67, 70)'),
  ('telemedicine',       'Remote diagnosis and treatment over video',
                         'PDPA Art. 6(1)(6): written consent; Telemedicine Regulations'),
  ('recording',          'Recording images or video of the patient as evidence',
                         'PDPA Art. 6(1)(6): written consent'),
  ('sharing',            'Sharing records with another healthcare provider',
                         'PDPA Art. 6(1)(6): written consent'),
  ('statistics',         'De-identified statistics on the service',
                         'PDPA Art. 6(1)(4): statistics or research on data that cannot identify the patient'),
  ('patient_access',     'The patient reading their own records',
                         'PDPA Art. 3: the data subject''s right to review their data'),
  ('records_management', 'Retention, integrity checks and destruction of records by the custodian',
                         'PDPA Art. 6(1)(1): required by law (Medical Care Act Art. 70)')
ON CONFLICT (purpose_code) DO NOTHING;

-- ---------------------------------------------------------------- privacy notice (DM-008)
-- Version 1, which patients acknowledge when they register (POST /api/patients names the version).
-- Dated before every synthetic registration. Later versions are published with POST
-- /api/privacy-notices and are never edited.
INSERT INTO privacy_notice (notice_version, body, published_at) VALUES (1, $notice$Privacy notice (version 1) - synthetic demo system

Purpose: we collect your personal and medical data to schedule hospital appointments, home visits and
remote consultations,
to keep your medical record, and to dispatch patrol cars in emergencies.
Data categories: identity and contact details, home location, appointments, diagnoses, prescriptions,
and images or videos you or your doctor upload with your consent.
Use: only the care team treating you can see your clinical records; every access is logged.
Retention: medical records are kept for at least 7 years, or until 7 years after a minor turns 18.
Your rights: you may ask to see or copy your records, ask for corrections, and withdraw consents for
recording and sharing at any time (Personal Data Protection Act, Art. 3).$notice$,
  TIMESTAMPTZ '2015-01-01 00:00:00+08')
ON CONFLICT (notice_version) DO NOTHING;

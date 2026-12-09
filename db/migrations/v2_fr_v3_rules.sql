-- FR v3 booking and emergency rules on an existing PostgreSQL v2 database.
-- New volumes get the same columns from design/schema_tables.sql; apply this once to older ones:
--   psql -v ON_ERROR_STOP=1 -f db/migrations/v2_fr_v3_rules.sql
--
-- * ADM-002 / GFR-008: a doctor's weekly hours have a setting, hospital or home_visit. Home-visit
--   hours name the patrol car the doctor rides in, and each generated slot copies both. Existing
--   rows keep setting NULL, which the backend treats as "either setting" (v2 data).
-- * GFR-009: a patrol car carries at most one doctor at a time.
-- * RT-005: patients report emergencies by phone; the administrator records the caller.
-- * GFR-013: the doctor who attends an emergency (assigned_doctor_id, doctor_assigned_at).
-- * RT-008 email: email_outbox, the emails waiting to be sent for patient notifications.
BEGIN;

ALTER TABLE doctor_availability
    ADD COLUMN IF NOT EXISTS setting TEXT CHECK (setting IN ('hospital', 'home_visit')),
    ADD COLUMN IF NOT EXISTS patrol_car_id INT REFERENCES patrol_car,
    DROP CONSTRAINT IF EXISTS doctor_availability_setting_car_check,
    ADD CONSTRAINT doctor_availability_setting_car_check
        CHECK (CASE setting WHEN 'home_visit' THEN patrol_car_id IS NOT NULL ELSE patrol_car_id IS NULL END);

ALTER TABLE doctor_slot
    ADD COLUMN IF NOT EXISTS setting TEXT CHECK (setting IN ('hospital', 'home_visit')),
    ADD COLUMN IF NOT EXISTS patrol_car_id INT REFERENCES patrol_car,
    DROP CONSTRAINT IF EXISTS doctor_slot_setting_car_check,
    ADD CONSTRAINT doctor_slot_setting_car_check
        CHECK (CASE setting WHEN 'home_visit' THEN patrol_car_id IS NOT NULL ELSE patrol_car_id IS NULL END),
    DROP CONSTRAINT IF EXISTS doctor_slot_one_doctor_per_car,
    ADD CONSTRAINT doctor_slot_one_doctor_per_car
        EXCLUDE USING gist (patrol_car_id WITH =, tstzrange(starts_at, ends_at) WITH &&) WHERE (patrol_car_id IS NOT NULL);

ALTER TABLE emergency_alert
    ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'doctor' CHECK (source IN ('phone', 'doctor')),
    ADD COLUMN IF NOT EXISTS caller_name TEXT,
    ADD COLUMN IF NOT EXISTS caller_relationship TEXT
        CHECK (caller_relationship IN ('self', 'guardian', 'family', 'other')),
    ADD COLUMN IF NOT EXISTS assigned_doctor_id INT REFERENCES doctor,
    ADD COLUMN IF NOT EXISTS doctor_assigned_at TIMESTAMPTZ;

-- Alerts entered before this rule get source 'doctor' (raised by staff) from the column default.
ALTER TABLE emergency_alert
    DROP CONSTRAINT IF EXISTS emergency_alert_caller_check,
    ADD CONSTRAINT emergency_alert_caller_check
        CHECK (source <> 'phone' OR (caller_name IS NOT NULL AND caller_relationship IS NOT NULL));

CREATE TABLE IF NOT EXISTS email_outbox (
  email_id BIGSERIAL PRIMARY KEY,
  notification_id BIGINT NOT NULL UNIQUE REFERENCES notification,
  to_address TEXT NOT NULL,
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','failed')),
  attempts SMALLINT NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  sent_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS email_outbox_status_email_id_idx ON email_outbox (status, email_id);

COMMIT;

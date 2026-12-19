-- PAT-002, GFR-007 (2026-12-20): the "General / not sure" department is `GEN` (General) instead of
-- `FM` (Family medicine). Same doctors and the same role; only the code and the name change.
-- A database loaded from the current seed already has GEN. Apply this once to one loaded from an
-- older seed, such as the team's shared Supabase, as the database owner:
--   psql "<POSTGRES_URI>" -v ON_ERROR_STOP=1 -f db/migrations/v2_general_specialty.sql
-- Doctors and care requests move to GEN, then FM is removed. Neo4j follows through the outbox
-- (graph_sync_outbox) when the outbox worker runs. Safe to run twice: the second time changes nothing.
BEGIN;

INSERT INTO specialty (specialty_code, name, required_equipment_type)
SELECT 'GEN', 'General', required_equipment_type FROM specialty WHERE specialty_code = 'FM'
ON CONFLICT (specialty_code) DO NOTHING;

UPDATE doctor SET specialty_code = 'GEN', updated_at = now() WHERE specialty_code = 'FM';
UPDATE care_request SET specialty_code = 'GEN', updated_at = now() WHERE specialty_code = 'FM';
DELETE FROM specialty WHERE specialty_code = 'FM';

COMMIT;

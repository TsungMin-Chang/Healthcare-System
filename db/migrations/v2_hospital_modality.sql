-- PAT-002 (v3): hospital appointments on an existing PostgreSQL v2 database.
-- New volumes get the same CHECKs from design/schema_tables.sql; apply this once to older ones:
--   psql -v ON_ERROR_STOP=1 -f db/migrations/v2_hospital_modality.sql
--
-- care_request, appointment and diagnosis accept modality 'Hospital' (the patient comes to the
-- hospital, no patrol car) besides 'Offline' (home visit) and 'Remote'. Existing rows are unchanged.
-- Safe to run twice. To undo, run the same block with the list ('Offline','Remote')
-- (that fails while any 'Hospital' row exists).
BEGIN;

DO $$
DECLARE
    t   TEXT;
    con TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['care_request', 'appointment', 'diagnosis'] LOOP
        -- drop the existing CHECK on modality, whatever it is called
        FOR con IN
            SELECT c.conname FROM pg_constraint AS c
             WHERE c.conrelid = t::regclass AND c.contype = 'c'
               AND pg_get_constraintdef(c.oid) LIKE '%modality%'
        LOOP
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', t, con);
        END LOOP;
        EXECUTE format(
            'ALTER TABLE %I ADD CONSTRAINT %I CHECK (modality IN (''Offline'', ''Remote'', ''Hospital''))',
            t, t || '_modality_check');
    END LOOP;
END $$;

COMMIT;

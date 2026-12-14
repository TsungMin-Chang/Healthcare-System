-- Supabase only: close the automatic public Data API on this project's tables.
--
-- Supabase publishes every table in the "public" schema through its REST/GraphQL API, using the
-- "anon" key that is meant to sit in browser code. Our patient tables must not be reachable that way.
-- The FastAPI backend connects directly as the database owner (postgres), so it is not affected.
--
-- Run it in the Supabase SQL editor (or psql) AFTER schema_tables.sql, and again after loading the
-- road network or adding tables. Safe to re-run. Do NOT run it on the local Docker database
-- (it does nothing there anyway, because the anon/authenticated roles don't exist).
DO $$
DECLARE t record;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    RAISE NOTICE 'No Supabase API roles here; nothing to do.';
    RETURN;
  END IF;

  -- 1. Row Level Security on every table we own. With no policies, API roles see zero rows.
  FOR t IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND pg_has_role(c.relowner, 'USAGE') LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.relname);
  END LOOP;

  -- 2. Take away table, sequence and function rights from the API roles, now and for future objects.
  REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
  REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;
  REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated;
  ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
  ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;
  ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM anon, authenticated;
  RAISE NOTICE 'Data API closed for all tables in public.';
END $$;

-- Check: every table should show rls_enabled = true (spatial_ref_sys belongs to PostGIS and may stay false).
SELECT c.relname AS table_name, c.relrowsecurity AS rls_enabled
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public' AND c.relkind = 'r'
 ORDER BY rls_enabled, table_name;

-- Creates the low-privilege PostgreSQL role `erp_visitor` used by the
-- Visitor sandbox engine (VISITOR_DATABASE_URL).
--
-- Security invariants (enforced by startup self-check):
--   1. `erp_visitor` has NO privileges on schema `iam` (users, sessions, API keys, audit_log).
--   2. `erp_visitor` has SELECT only (no INSERT/UPDATE/DELETE/TRUNCATE) on `public` tables.
--   3. `erp_visitor` gets ALL privileges only on dynamically created `vis_<hex>` sandbox schemas.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_visitor') THEN
        CREATE ROLE erp_visitor LOGIN PASSWORD 'erp_visitor_sandbox_only';
    END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS iam;
REVOKE ALL ON SCHEMA iam FROM PUBLIC, erp_visitor;
GRANT USAGE ON SCHEMA public TO erp_visitor;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO erp_visitor;

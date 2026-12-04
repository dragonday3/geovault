-- 0014: the API's runtime role (risk R-15: tampering with the audit log by a compromised app).
--
-- geovault_app owns every table and runs migrations; the API connects as geovault_api
-- (db/init/25_api_role.sh). geovault_api gets data access only. On audit_log it can INSERT and
-- SELECT: no UPDATE, DELETE or TRUNCATE. Retention reaches old audit rows only through
-- audit_retention() below, which refuses anything younger than the legal floor.

CREATE FUNCTION audit_retention(minimise_days int, delete_days int,
                                OUT minimised bigint, OUT deleted bigint)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    -- DPDP Rules r.6(1)(e)/r.8(3): logs kept in full for at least one year. Enforced here as
    -- well as in app/services/retention.py, so a compromised API cannot pass a shorter period.
    IF minimise_days < 365 OR delete_days < minimise_days THEN
        RAISE EXCEPTION 'audit retention below the 365-day floor (minimise %, delete %)',
            minimise_days, delete_days USING ERRCODE = 'check_violation';
    END IF;
    UPDATE audit_log SET ip = NULL, user_agent = NULL
     WHERE created_at < now() - make_interval(days => minimise_days)
       AND (ip IS NOT NULL OR user_agent IS NOT NULL);
    GET DIAGNOSTICS minimised = ROW_COUNT;
    DELETE FROM audit_log WHERE created_at < now() - make_interval(days => delete_days);
    GET DIAGNOSTICS deleted = ROW_COUNT;
END
$$;

REVOKE ALL ON FUNCTION audit_retention(int, int) FROM PUBLIC;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'geovault_api') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO geovault_api;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO geovault_api;
        -- Tables added by later migrations get the same data access automatically.
        ALTER DEFAULT PRIVILEGES FOR ROLE geovault_app IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO geovault_api;
        ALTER DEFAULT PRIVILEGES FOR ROLE geovault_app IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO geovault_api;

        REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM geovault_api;
        REVOKE ALL ON schema_migrations FROM geovault_api;
        GRANT EXECUTE ON FUNCTION audit_retention(int, int) TO geovault_api;
    END IF;
END
$$;

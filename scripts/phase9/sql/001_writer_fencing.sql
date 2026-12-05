-- Phase 9.5 Local Lab SQL fence contract.
-- Apply separately to each lab PostgreSQL region after dr_kafka tables exist.
-- Do NOT treat this as provider fencing, Patroni DCS, or a production security boundary.

CREATE SCHEMA IF NOT EXISTS dr_control;

CREATE TABLE IF NOT EXISTS dr_control.authority_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    cluster_id text NOT NULL,
    region char(1) NOT NULL CHECK (region IN ('A', 'B')),
    authority_epoch bigint NOT NULL CHECK (authority_epoch > 0),
    fencing_token bigint NOT NULL CHECK (fencing_token > 0),
    lease_expires_at timestamptz NOT NULL,
    max_clock_skew_seconds integer NOT NULL DEFAULT 2 CHECK (max_clock_skew_seconds >= 0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- A database login principal is registered to exactly one issued epoch/token.
-- The privileged authority adapter updates these rows; application roles must
-- not receive INSERT/UPDATE/DELETE on either control table.
CREATE TABLE IF NOT EXISTS dr_control.writer_principals (
    login_role name PRIMARY KEY,
    region char(1) NOT NULL CHECK (region IN ('A', 'B')),
    authority_epoch bigint NOT NULL CHECK (authority_epoch > 0),
    fencing_token bigint NOT NULL CHECK (fencing_token > 0),
    enabled boolean NOT NULL DEFAULT true,
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

REVOKE ALL ON SCHEMA dr_control FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA dr_control FROM PUBLIC;

CREATE OR REPLACE FUNCTION dr_control.assert_writer_authority()
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_control
AS $function$
DECLARE
    principal_region char(1);
    principal_epoch bigint;
    principal_token bigint;
    principal_enabled boolean;
    active_region char(1);
    active_epoch bigint;
    active_token bigint;
    lease_expiry timestamptz;
    skew_seconds integer;
BEGIN
    SELECT region, authority_epoch, fencing_token, enabled
      INTO principal_region, principal_epoch, principal_token, principal_enabled
      FROM dr_control.writer_principals
     WHERE login_role = session_user::name;

    IF NOT FOUND OR principal_enabled IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'DR_FENCE_DENIED: database principal has no enabled writer grant'
            USING ERRCODE = '55000';
    END IF;

    SELECT region, authority_epoch, fencing_token, lease_expires_at, max_clock_skew_seconds
      INTO active_region, active_epoch, active_token, lease_expiry, skew_seconds
      FROM dr_control.authority_state
     WHERE singleton = true;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'DR_FENCE_DENIED: active authority record is missing'
            USING ERRCODE = '55000';
    END IF;

    IF principal_region <> active_region
       OR principal_epoch <> active_epoch
       OR principal_token <> active_token THEN
        RAISE EXCEPTION 'DR_FENCE_DENIED: stale writer epoch or fencing token'
            USING ERRCODE = '55000';
    END IF;

    IF clock_timestamp() >= lease_expiry - make_interval(secs => skew_seconds) THEN
        RAISE EXCEPTION 'DR_FENCE_DENIED: lease expired or inside clock-skew safety margin'
            USING ERRCODE = '55000';
    END IF;
END;
$function$;

CREATE OR REPLACE FUNCTION dr_control.enforce_writer_fencing()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_control
AS $function$
BEGIN
    PERFORM dr_control.assert_writer_authority();
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$function$;

-- Attach fences to the existing Phase 7 integrated-consumer business ledger
-- tables. Re-run this block after creating a table that was absent at install.
DO $block$
DECLARE
    table_name text;
    relation_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'processed_events',
        'payment_effects',
        'consumer_delivery_attempts'
    ] LOOP
        relation_name := format('dr_kafka.%I', table_name);
        IF to_regclass(relation_name) IS NOT NULL THEN
            EXECUTE format('DROP TRIGGER IF EXISTS dr_writer_fencing ON %s', relation_name);
            EXECUTE format(
                'CREATE TRIGGER dr_writer_fencing BEFORE INSERT OR UPDATE OR DELETE ON %s '
                'FOR EACH ROW EXECUTE FUNCTION dr_control.enforce_writer_fencing()',
                relation_name
            );
        END IF;
    END LOOP;
END;
$block$;

-- Verify trigger coverage after installation:
-- SELECT c.relname, t.tgname
-- FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
-- JOIN pg_namespace n ON n.oid=c.relnamespace
-- WHERE n.nspname='dr_kafka' AND t.tgname='dr_writer_fencing' AND NOT t.tgisinternal;

-- Phase 10 Local Lab: duplicate/conflicting event replay guard.
-- Apply explicitly to a disposable or approved lab PostgreSQL database.
-- This migration does not modify the existing dr_kafka business tables.

CREATE SCHEMA IF NOT EXISTS dr_recovery;

CREATE TABLE IF NOT EXISTS dr_recovery.event_replay_guard (
    event_id text PRIMARY KEY,
    idempotency_key text NOT NULL UNIQUE,
    payload_sha256 char(64) NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    first_seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

REVOKE ALL ON SCHEMA dr_recovery FROM PUBLIC;
REVOKE ALL ON TABLE dr_recovery.event_replay_guard FROM PUBLIC;

CREATE OR REPLACE FUNCTION dr_recovery.classify_event_replay(
    p_event_id text,
    p_idempotency_key text,
    p_payload_sha256 text
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_recovery
AS $function$
DECLARE
    inserted boolean := false;
    existing_event_id text;
    existing_key text;
    existing_hash char(64);
BEGIN
    IF p_event_id IS NULL OR btrim(p_event_id) = ''
       OR p_idempotency_key IS NULL OR btrim(p_idempotency_key) = ''
       OR p_payload_sha256 IS NULL OR p_payload_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'DR_REPLAY_INVALID: event identity and SHA-256 are required'
            USING ERRCODE = '22023';
    END IF;

    INSERT INTO dr_recovery.event_replay_guard(event_id, idempotency_key, payload_sha256)
    VALUES (p_event_id, p_idempotency_key, p_payload_sha256)
    ON CONFLICT DO NOTHING
    RETURNING true INTO inserted;

    IF inserted THEN
        RETURN 'APPLY';
    END IF;

    SELECT event_id, idempotency_key, payload_sha256
      INTO existing_event_id, existing_key, existing_hash
      FROM dr_recovery.event_replay_guard
     WHERE event_id = p_event_id OR idempotency_key = p_idempotency_key
     ORDER BY CASE WHEN event_id = p_event_id THEN 0 ELSE 1 END
     LIMIT 1
     FOR KEY SHARE;

    IF existing_event_id = p_event_id
       AND existing_key = p_idempotency_key
       AND existing_hash = p_payload_sha256 THEN
        RETURN 'DUPLICATE';
    END IF;

    RETURN 'CONFLICT';
END;
$function$;

CREATE OR REPLACE FUNCTION dr_recovery.reject_replay_guard_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $function$
BEGIN
    RAISE EXCEPTION 'DR_REPLAY_AUDIT_APPEND_ONLY: UPDATE/DELETE is forbidden'
        USING ERRCODE = '55000';
END;
$function$;

DROP TRIGGER IF EXISTS event_replay_guard_no_update ON dr_recovery.event_replay_guard;
CREATE TRIGGER event_replay_guard_no_update
BEFORE UPDATE ON dr_recovery.event_replay_guard
FOR EACH ROW EXECUTE FUNCTION dr_recovery.reject_replay_guard_mutation();

DROP TRIGGER IF EXISTS event_replay_guard_no_delete ON dr_recovery.event_replay_guard;
CREATE TRIGGER event_replay_guard_no_delete
BEFORE DELETE ON dr_recovery.event_replay_guard
FOR EACH ROW EXECUTE FUNCTION dr_recovery.reject_replay_guard_mutation();

-- Application principals may classify events, but cannot mutate the guard table.
GRANT USAGE ON SCHEMA dr_recovery TO dr_app;
GRANT EXECUTE ON FUNCTION dr_recovery.classify_event_replay(text, text, text) TO dr_app;
REVOKE ALL ON TABLE dr_recovery.event_replay_guard FROM dr_app;

-- Integration requirement:
-- Call classify_event_replay() in the SAME database transaction as the
-- corresponding payment/business effect. 'APPLY' permits the effect insert;
-- 'DUPLICATE' skips the effect; 'CONFLICT' must be quarantined and alerted.
-- A function result alone does not atomically commit an external Kafka offset.

-- Transactional outbox contract. Producers must INSERT the outbox row in the
-- same transaction as the business-state change. Delivery is at-least-once;
-- consumers still need the replay guard above.
CREATE TABLE IF NOT EXISTS dr_recovery.transactional_outbox (
    outbox_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregate_type text NOT NULL,
    aggregate_id text NOT NULL,
    event_type text NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz,
    lease_owner text,
    lease_until timestamptz,
    publish_attempts integer NOT NULL DEFAULT 0 CHECK (publish_attempts >= 0),
    last_error text,
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL))
);

CREATE INDEX IF NOT EXISTS transactional_outbox_pending_idx
    ON dr_recovery.transactional_outbox(created_at, outbox_id)
    WHERE published_at IS NULL;

CREATE TABLE IF NOT EXISTS dr_recovery.outbox_delivery_attempts (
    attempt_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    outbox_id uuid NOT NULL REFERENCES dr_recovery.transactional_outbox(outbox_id),
    worker_id text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('CLAIMED', 'PUBLISHED', 'FAILED')),
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    detail text
);

REVOKE ALL ON TABLE dr_recovery.transactional_outbox FROM PUBLIC;
REVOKE ALL ON TABLE dr_recovery.outbox_delivery_attempts FROM PUBLIC;

CREATE OR REPLACE FUNCTION dr_recovery.enqueue_event(
    p_aggregate_type text,
    p_aggregate_id text,
    p_event_type text,
    p_idempotency_key text,
    p_payload jsonb
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_recovery
AS $function$
DECLARE
    created_id uuid;
BEGIN
    IF p_aggregate_type IS NULL OR btrim(p_aggregate_type) = ''
       OR p_aggregate_id IS NULL OR btrim(p_aggregate_id) = ''
       OR p_event_type IS NULL OR btrim(p_event_type) = ''
       OR p_idempotency_key IS NULL OR btrim(p_idempotency_key) = ''
       OR p_payload IS NULL THEN
        RAISE EXCEPTION 'DR_OUTBOX_INVALID_EVENT: required fields are missing'
            USING ERRCODE = '22023';
    END IF;
    INSERT INTO dr_recovery.transactional_outbox(
        aggregate_type, aggregate_id, event_type, idempotency_key, payload
    ) VALUES (
        p_aggregate_type, p_aggregate_id, p_event_type, p_idempotency_key, p_payload
    ) RETURNING outbox_id INTO created_id;
    RETURN created_id;
END;
$function$;

CREATE OR REPLACE FUNCTION dr_recovery.claim_outbox_batch(
    p_worker_id text,
    p_batch_size integer DEFAULT 100,
    p_lease_seconds integer DEFAULT 30
)
RETURNS SETOF dr_recovery.transactional_outbox
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_recovery
AS $function$
BEGIN
    IF p_worker_id IS NULL OR btrim(p_worker_id) = ''
       OR p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 1000
       OR p_lease_seconds IS NULL OR p_lease_seconds < 1 OR p_lease_seconds > 3600 THEN
        RAISE EXCEPTION 'DR_OUTBOX_INVALID_CLAIM: invalid worker, batch size or lease'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH picked AS (
        SELECT outbox_id
          FROM dr_recovery.transactional_outbox
         WHERE published_at IS NULL
           AND (lease_until IS NULL OR lease_until < clock_timestamp())
         ORDER BY created_at, outbox_id
         FOR UPDATE SKIP LOCKED
         LIMIT p_batch_size
    ), claimed AS (
        UPDATE dr_recovery.transactional_outbox o
           SET lease_owner = p_worker_id,
               lease_until = clock_timestamp() + make_interval(secs => p_lease_seconds),
               publish_attempts = publish_attempts + 1
          FROM picked
         WHERE o.outbox_id = picked.outbox_id
        RETURNING o.*
    ), logged AS (
        INSERT INTO dr_recovery.outbox_delivery_attempts(outbox_id, worker_id, outcome)
        SELECT outbox_id, p_worker_id, 'CLAIMED' FROM claimed
        RETURNING outbox_id
    )
    SELECT c.* FROM claimed c JOIN logged l USING (outbox_id);
END;
$function$;

CREATE OR REPLACE FUNCTION dr_recovery.mark_outbox_published(
    p_outbox_id uuid,
    p_worker_id text
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_recovery
AS $function$
DECLARE
    changed integer;
BEGIN
    UPDATE dr_recovery.transactional_outbox
       SET published_at = clock_timestamp(), lease_owner = NULL,
           lease_until = NULL, last_error = NULL
     WHERE outbox_id = p_outbox_id
       AND published_at IS NULL
       AND lease_owner = p_worker_id
       AND lease_until >= clock_timestamp();
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed = 1 THEN
        INSERT INTO dr_recovery.outbox_delivery_attempts(outbox_id, worker_id, outcome)
        VALUES (p_outbox_id, p_worker_id, 'PUBLISHED');
        RETURN true;
    END IF;
    RETURN false;
END;
$function$;

CREATE OR REPLACE FUNCTION dr_recovery.record_outbox_publish_failure(
    p_outbox_id uuid,
    p_worker_id text,
    p_detail text
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, dr_recovery
AS $function$
DECLARE
    changed integer;
BEGIN
    UPDATE dr_recovery.transactional_outbox
       SET lease_owner = NULL, lease_until = NULL, last_error = left(COALESCE(p_detail, 'unknown'), 2000)
     WHERE outbox_id = p_outbox_id
       AND published_at IS NULL
       AND lease_owner = p_worker_id;
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed = 1 THEN
        INSERT INTO dr_recovery.outbox_delivery_attempts(outbox_id, worker_id, outcome, detail)
        VALUES (p_outbox_id, p_worker_id, 'FAILED', left(COALESCE(p_detail, 'unknown'), 2000));
        RETURN true;
    END IF;
    RETURN false;
END;
$function$;

REVOKE ALL ON TABLE dr_recovery.transactional_outbox FROM dr_app;
REVOKE ALL ON TABLE dr_recovery.outbox_delivery_attempts FROM dr_app;
GRANT EXECUTE ON FUNCTION dr_recovery.enqueue_event(text, text, text, text, jsonb) TO dr_app;
GRANT EXECUTE ON FUNCTION dr_recovery.claim_outbox_batch(text, integer, integer) TO dr_app;
GRANT EXECUTE ON FUNCTION dr_recovery.mark_outbox_published(uuid, text) TO dr_app;
GRANT EXECUTE ON FUNCTION dr_recovery.record_outbox_publish_failure(uuid, text, text) TO dr_app;

-- Production integration must separate producer and publisher principals.
-- This lab migration grants a minimal shared role because the existing lab
-- only has dr_app. A production profile must split outbox writer and publisher
-- identities, and constrain worker_id to authenticated workload identity.

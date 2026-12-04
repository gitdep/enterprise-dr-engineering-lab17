\set ON_ERROR_STOP on

-- Phase 7 cross-layer integration schema. Apply ONLY to the current writable
-- primary; PostgreSQL physical streaming replication carries it to the standby.
CREATE SCHEMA IF NOT EXISTS dr_kafka AUTHORIZATION dr_admin;

CREATE TABLE IF NOT EXISTS dr_kafka.processed_events (
    event_id UUID PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    payload_sha256 CHAR(64) NOT NULL,
    event_type TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS dr_kafka.payment_effects (
    effect_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE REFERENCES dr_kafka.processed_events(idempotency_key),
    account_id TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    currency CHAR(3) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS dr_kafka.consumer_delivery_attempts (
    attempt_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL,
    consumer_group TEXT NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS consumer_delivery_attempts_key_idx
    ON dr_kafka.consumer_delivery_attempts (idempotency_key);

GRANT USAGE ON SCHEMA dr_kafka TO dr_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA dr_kafka TO dr_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dr_kafka TO dr_app;
ALTER DEFAULT PRIVILEGES FOR ROLE dr_admin IN SCHEMA dr_kafka
    GRANT SELECT, INSERT ON TABLES TO dr_app;
ALTER DEFAULT PRIVILEGES FOR ROLE dr_admin IN SCHEMA dr_kafka
    GRANT USAGE, SELECT ON SEQUENCES TO dr_app;

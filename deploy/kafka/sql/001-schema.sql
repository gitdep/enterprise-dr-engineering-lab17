\set ON_ERROR_STOP on

\getenv dr_app_password DR_APP_PASSWORD
CREATE ROLE dr_app LOGIN PASSWORD :'dr_app_password';
CREATE SCHEMA dr_kafka AUTHORIZATION dr_admin;

CREATE TABLE dr_kafka.processed_events (
    event_id UUID PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    payload_sha256 CHAR(64) NOT NULL,
    event_type TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE dr_kafka.payment_effects (
    effect_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE REFERENCES dr_kafka.processed_events(idempotency_key),
    account_id TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    currency CHAR(3) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE dr_kafka.consumer_delivery_attempts (
    attempt_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL,
    consumer_group TEXT NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX consumer_delivery_attempts_key_idx
    ON dr_kafka.consumer_delivery_attempts (idempotency_key);

GRANT USAGE ON SCHEMA dr_kafka TO dr_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA dr_kafka TO dr_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dr_kafka TO dr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA dr_kafka GRANT SELECT, INSERT ON TABLES TO dr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA dr_kafka GRANT USAGE, SELECT ON SEQUENCES TO dr_app;

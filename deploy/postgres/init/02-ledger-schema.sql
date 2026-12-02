\set ON_ERROR_STOP on

CREATE SCHEMA dr_lab AUTHORIZATION dr_admin;

CREATE TABLE dr_lab.ledger_transactions (
    tx_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key TEXT NOT NULL UNIQUE,
    from_account TEXT NOT NULL,
    to_account TEXT NOT NULL,
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CHECK (from_account <> to_account)
);

CREATE TABLE dr_lab.ledger_entries (
    entry_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tx_id UUID NOT NULL REFERENCES dr_lab.ledger_transactions(tx_id),
    account_id TEXT NOT NULL,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('DEBIT', 'CREDIT')),
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX ledger_entries_tx_id_idx ON dr_lab.ledger_entries(tx_id);
CREATE INDEX ledger_entries_account_id_idx ON dr_lab.ledger_entries(account_id);

CREATE FUNCTION dr_lab.assert_transaction_balanced() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE
    entry_count BIGINT;
    debit_total NUMERIC;
    credit_total NUMERIC;
BEGIN
    SELECT COUNT(*),
           COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'DEBIT'), 0),
           COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'CREDIT'), 0)
      INTO entry_count, debit_total, credit_total
      FROM dr_lab.ledger_entries
     WHERE tx_id = NEW.tx_id;

    IF entry_count <> 2 OR debit_total <> credit_total THEN
        RAISE EXCEPTION 'unbalanced ledger transaction %, entries %, debit %, credit %',
            NEW.tx_id, entry_count, debit_total, credit_total;
    END IF;

    IF EXISTS (
        SELECT account_id
          FROM dr_lab.ledger_entries
         WHERE account_id <> 'SYSTEM'
         GROUP BY account_id
        HAVING SUM(CASE WHEN entry_type = 'CREDIT' THEN amount_minor ELSE -amount_minor END) < 0
    ) THEN
        RAISE EXCEPTION 'ledger debit would create a negative non-system account balance';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER ledger_transaction_balanced
AFTER INSERT ON dr_lab.ledger_entries
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION dr_lab.assert_transaction_balanced();

CREATE CONSTRAINT TRIGGER ledger_transaction_must_have_entries
AFTER INSERT ON dr_lab.ledger_transactions
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION dr_lab.assert_transaction_balanced();

CREATE VIEW dr_lab.account_balances AS
SELECT account_id,
       SUM(CASE WHEN entry_type = 'CREDIT' THEN amount_minor ELSE -amount_minor END)::BIGINT AS balance_minor
  FROM dr_lab.ledger_entries
 GROUP BY account_id;

CREATE TABLE dr_lab.dr_probe (
    probe_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    marker TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- Seed funds with a balanced opening journal entry.
WITH tx AS (
    INSERT INTO dr_lab.ledger_transactions(idempotency_key, from_account, to_account, amount_minor)
    VALUES ('opening-funding-v1', 'SYSTEM', 'alice', 100000000)
    RETURNING tx_id, amount_minor, from_account, to_account
)
INSERT INTO dr_lab.ledger_entries(tx_id, account_id, entry_type, amount_minor)
SELECT tx_id, from_account, 'DEBIT', amount_minor FROM tx
UNION ALL
SELECT tx_id, to_account, 'CREDIT', amount_minor FROM tx;

GRANT USAGE ON SCHEMA dr_lab TO dr_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA dr_lab TO dr_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dr_lab TO dr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA dr_lab GRANT SELECT, INSERT ON TABLES TO dr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA dr_lab GRANT USAGE, SELECT ON SEQUENCES TO dr_app;

\set ON_ERROR_STOP on
BEGIN;
-- Make the durability contract explicit for this critical financial write.
-- The app role also defaults to on, but this statement protects this helper
-- from a pooled session carrying a weaker prior setting.
SET LOCAL synchronous_commit = on;
INSERT INTO dr_lab.ledger_transactions(idempotency_key, from_account, to_account, amount_minor)
VALUES (:'key', :'from_account', :'to_account', :'amount_minor'::BIGINT)
ON CONFLICT (idempotency_key) DO NOTHING
RETURNING tx_id \gset

\if :{?tx_id}
  INSERT INTO dr_lab.ledger_entries(tx_id, account_id, entry_type, amount_minor)
  VALUES
    (:'tx_id'::UUID, :'from_account', 'DEBIT', :'amount_minor'::BIGINT),
    (:'tx_id'::UUID, :'to_account', 'CREDIT', :'amount_minor'::BIGINT);
  \echo 'Created new balanced ledger transaction:' :tx_id
\else
  SELECT 1 / CASE WHEN EXISTS (
      SELECT 1
        FROM dr_lab.ledger_transactions
       WHERE idempotency_key = :'key'
         AND from_account = :'from_account'
         AND to_account = :'to_account'
         AND amount_minor = :'amount_minor'::BIGINT
  ) THEN 1 ELSE 0 END AS idempotency_payload_matches \gset
  \echo 'Idempotent replay: same request already exists; no new ledger entries created.'
\endif
COMMIT;

SELECT tx_id, idempotency_key, from_account, to_account, amount_minor, created_at
  FROM dr_lab.ledger_transactions
 WHERE idempotency_key = :'key';

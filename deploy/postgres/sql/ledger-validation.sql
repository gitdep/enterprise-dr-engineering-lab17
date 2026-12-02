\set ON_ERROR_STOP on
SELECT COUNT(*) AS transaction_count FROM dr_lab.ledger_transactions;
SELECT COUNT(*) AS ledger_entry_count FROM dr_lab.ledger_entries;
SELECT COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'DEBIT'), 0) AS total_debit,
       COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'CREDIT'), 0) AS total_credit,
       COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'DEBIT'), 0) =
       COALESCE(SUM(amount_minor) FILTER (WHERE entry_type = 'CREDIT'), 0) AS globally_balanced
  FROM dr_lab.ledger_entries;
SELECT account_id, balance_minor FROM dr_lab.account_balances ORDER BY account_id;

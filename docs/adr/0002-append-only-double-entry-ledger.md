# ADR-0002: Append-only double-entry ledger for the lab

- Status: Accepted
- Context: A DR exercise should make financial-data integrity visible and testable.
- Decision: Every transfer writes one transaction plus balanced debit and credit entries. Transactions are sequenced and hash chained. Balances are derived from opening balances and journal entries.
- Consequences: This is a small educational ledger, not a production accounting system. Production needs authorization, currencies, account controls, settlement, reversals, audit access separation, high concurrency testing and formal accounting review.

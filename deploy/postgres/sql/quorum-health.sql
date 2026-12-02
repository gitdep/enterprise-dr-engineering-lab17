\set ON_ERROR_STOP on

SELECT current_setting('server_version') AS server_version,
       pg_is_in_recovery() AS in_recovery,
       current_setting('synchronous_commit') AS synchronous_commit,
       current_setting('synchronous_standby_names') AS synchronous_standby_names,
       (SELECT system_identifier FROM pg_control_system()) AS system_identifier;

SELECT application_name,
       state,
       sync_state,
       sent_lsn,
       write_lsn,
       flush_lsn,
       replay_lsn,
       pg_size_pretty(GREATEST(0, pg_wal_lsn_diff(pg_current_wal_flush_lsn(), flush_lsn))::bigint) AS flush_gap
FROM pg_stat_replication
ORDER BY application_name;

SELECT slot_name, slot_type, active, restart_lsn
FROM pg_replication_slots
ORDER BY slot_name;

SELECT status, sender_host, written_lsn, flushed_lsn,
       received_tli, latest_end_lsn
FROM pg_stat_wal_receiver;

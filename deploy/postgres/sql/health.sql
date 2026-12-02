\set ON_ERROR_STOP on
SELECT current_setting('server_version') AS server_version,
       inet_server_addr() AS server_addr,
       pg_is_in_recovery() AS in_recovery;

\set ON_ERROR_STOP on
SELECT format('CREATE ROLE dr_app WITH LOGIN PASSWORD %L', :'app_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dr_app')
\gexec
ALTER ROLE dr_app SET synchronous_commit = on;
CREATE DATABASE dr_lab OWNER dr_admin;

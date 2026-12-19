#!/bin/sh
# Runs once on an empty volume. Also safe when sourced by the image entrypoint.
# PostgreSQL reads the application secret itself. Never pass it via argv or psql.
psql --no-psqlrc --no-password --set=ON_ERROR_STOP=on \
    --username postgres --dbname agentdemo_server <<'SQL'
BEGIN;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE ROLE agentdemo_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS;
SET LOCAL password_encryption = 'scram-sha-256';
DO $setup$
DECLARE
    secret text;
BEGIN
    secret := rtrim(pg_read_file('/run/secrets/app-password'), E'\r\n');
    IF secret !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Invalid application password file';
    END IF;
    BEGIN
        EXECUTE format('ALTER ROLE agentdemo_app LOGIN PASSWORD %L', secret);
    EXCEPTION WHEN OTHERS THEN
        -- Keep a failing dynamic statement out of the client and server logs.
        RAISE EXCEPTION 'Could not initialize the application role';
    END;
END;
$setup$;

-- Alembic owns the objects it creates. The administrator retains database
-- and extension ownership. No database-level CREATE for the application.
REVOKE ALL ON DATABASE agentdemo_server FROM PUBLIC;
GRANT CONNECT ON DATABASE agentdemo_server TO agentdemo_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO agentdemo_app;
COMMIT;
SQL

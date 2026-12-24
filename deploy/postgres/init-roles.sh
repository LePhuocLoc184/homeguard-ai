#!/bin/sh
# Least-privilege PostgreSQL initialization for HomeGuard AI
# Executed once by postgres:16/17-alpine on fresh data volume inside /docker-entrypoint-initdb.d/
set -e

MIGRATOR_USER="${POSTGRES_MIGRATOR_USER:-homeguard_migrator}"
MIGRATOR_PASS="${POSTGRES_MIGRATOR_PASSWORD:-ChangeMe_Migrator_Pass!}"
APP_USER="${POSTGRES_APP_USER:-homeguard_app}"
APP_PASS="${POSTGRES_APP_PASSWORD:-ChangeMe_App_Pass!}"
DB_NAME="${POSTGRES_DB:-homeguard}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$DB_NAME" <<-EOSQL
  SET password_encryption = 'scram-sha-256';

  DO \$\$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${MIGRATOR_USER}') THEN
      EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '${MIGRATOR_USER}', '${MIGRATOR_PASS}');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${APP_USER}') THEN
      EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '${APP_USER}', '${APP_PASS}');
    END IF;
  END
  \$\$;

  -- Enable fast trigram text search extension for Vietnamese AI descriptions
  CREATE EXTENSION IF NOT EXISTS pg_trgm;

  -- Lock down public schema creation to migrator/owner only
  REVOKE CREATE ON SCHEMA public FROM PUBLIC;
  GRANT USAGE, CREATE ON SCHEMA public TO "${MIGRATOR_USER}";
  GRANT USAGE ON SCHEMA public TO "${APP_USER}";
  GRANT CONNECT ON DATABASE "${DB_NAME}" TO "${MIGRATOR_USER}", "${APP_USER}";

  -- Default runtime privileges for tables/sequences created by migrator
  ALTER DEFAULT PRIVILEGES FOR ROLE "${MIGRATOR_USER}" IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "${APP_USER}";
  ALTER DEFAULT PRIVILEGES FOR ROLE "${MIGRATOR_USER}" IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO "${APP_USER}";

  -- Also allow migrator to manage existing tables if database already existed
  GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "${APP_USER}";
  GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "${APP_USER}";
EOSQL

-- Read-only login the LLM agent will use from week 2 on.
-- Run with:  psql -v ro_password='...' -f db/03_readonly_role.sql
-- Even if the model writes DROP TABLE, this role can only read, and slow queries are cut off.

SELECT format('CREATE ROLE agent_ro LOGIN PASSWORD %L', :'ro_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_ro')
\gexec

SELECT format('ALTER ROLE agent_ro PASSWORD %L', :'ro_password')
\gexec

ALTER ROLE agent_ro SET default_transaction_read_only = on;
ALTER ROLE agent_ro SET statement_timeout = '5s';
ALTER ROLE agent_ro SET idle_in_transaction_session_timeout = '30s';

SELECT format('GRANT CONNECT ON DATABASE %I TO agent_ro', current_database())
\gexec

GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;   -- includes views and materialized views
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO agent_ro;

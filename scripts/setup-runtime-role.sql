-- Run interactively as the database owner in the application database.
-- The psql password prompt avoids placing a plaintext password in command history.
SELECT 'CREATE ROLE internship_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='internship_runtime') \gexec
\password internship_runtime
GRANT USAGE ON SCHEMA public TO internship_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO internship_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO internship_runtime;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO internship_runtime;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO internship_runtime;

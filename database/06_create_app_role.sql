CREATE ROLE agrohelper_app
    WITH LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION;

GRANT CONNECT ON DATABASE agrohelper
    TO agrohelper_app;

GRANT USAGE ON SCHEMA core, staging, system
    TO agrohelper_app;

GRANT SELECT, INSERT, UPDATE
    ON ALL TABLES IN SCHEMA core, staging, system
    TO agrohelper_app;

GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA core, staging, system
    TO agrohelper_app;
-- Runs once when the postgres container's data volume is first created.
-- The postgis/postgis base image already creates POSTGRES_DB with the
-- postgis extension enabled; this script additionally provisions the
-- separate metadata database used by the Airflow LocalExecutor.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE DATABASE airflow;
CREATE USER airflow WITH PASSWORD 'airflow';
GRANT ALL PRIVILEGES ON DATABASE airflow TO airflow;
ALTER DATABASE airflow OWNER TO airflow;

-- Postgres 15+ no longer grants CREATE on the public schema to non-owners
-- by default, which breaks `airflow db migrate`. Fix that explicitly.
\c airflow
GRANT ALL ON SCHEMA public TO airflow;

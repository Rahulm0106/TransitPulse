"""Shared Postgres connection string, matching the same WAREHOUSE_* env
vars used by ingestion/load_to_warehouse.py and dbt_project/profiles.yml."""

import os


def get_connection_string():
    host = os.environ.get("WAREHOUSE_HOST", "localhost")
    port = os.environ.get("WAREHOUSE_PORT", "5434")
    db = os.environ.get("WAREHOUSE_DB", "transitpulse")
    user = os.environ.get("WAREHOUSE_USER", "transitpulse")
    password = os.environ.get("WAREHOUSE_PASSWORD", "transitpulse")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"

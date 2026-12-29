"""Drop and recreate the verification database.

Connection parameters follow the same ROOMBOOK_DB_* environment variables as
the Django settings (defaults target the local PostgreSQL 17.6 on 5433).
This helper is run by verifier/run.sh before ``manage.py migrate``.
"""
import os
import sys

import psycopg

name = sys.argv[1]
params = dict(
    dbname="postgres",
    host=os.environ.get("ROOMBOOK_DB_HOST", "127.0.0.1"),
    port=os.environ.get("ROOMBOOK_DB_PORT", "5433"),
    user=os.environ.get("ROOMBOOK_DB_USER", "postgres"),
    password=os.environ.get("ROOMBOOK_DB_PASSWORD", "clawhunt123"),
    autocommit=True,
)

with psycopg.connect(**params) as conn:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (name,),
        )
        cur.execute('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % name)
        cur.execute('CREATE DATABASE "%s" ENCODING \'UTF8\'' % name)

print("recreated", name)

import re, sys
sys.path.insert(0, r"D:\ClawHunt\deliverables\p18897-roombook-workspace\verifier")
import psycopg
name = sys.argv[1]
with psycopg.connect(dbname="postgres", host="127.0.0.1", port=5433, user="postgres", password="clawhunt123", autocommit=True) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (name,))
        cur.execute('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % name)
        cur.execute('CREATE DATABASE "%s" ENCODING \'UTF8\'' % name)
print("recreated", name)

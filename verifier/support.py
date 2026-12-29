"""Shared helpers for the roombook verifier (no dependency on booking code)."""
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_ZONE = ZoneInfo("Asia/Shanghai")
DB_PASSWORD = os.environ.get("ROOMBOOK_DB_PASSWORD", "clawhunt123")
DB_USER = os.environ.get("ROOMBOOK_DB_USER", "postgres")
DB_HOST = os.environ.get("ROOMBOOK_DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("ROOMBOOK_DB_PORT", "5433")


def db_name():
    """Name of the database prepared by run.sh and used by HTTP tests."""
    return os.environ.get("ROOMBOOK_DB_NAME", "roombook_verify")


def dsn(name):
    return dict(
        dbname=name,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )


def pg_connect(name=None, autocommit=True):
    return psycopg.connect(**dsn(name or db_name()), autocommit=autocommit)


def drop_create_db(name):
    """Drop a database if it exists and recreate it empty."""
    with psycopg.connect(**dsn("postgres"), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (name,),
            )
            cur.execute('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % name)
            cur.execute('CREATE DATABASE "%s" ENCODING \'UTF8\'' % name)


def _env_for(name):
    env = os.environ.copy()
    env["ROOMBOOK_DB_NAME"] = name
    env["DJANGO_SETTINGS_MODULE"] = "roombook.settings"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def manage(name, *args):
    """Run ``manage.py`` against a chosen database and capture the output."""
    cmd = [sys.executable, str(BASE_DIR / "manage.py")] + list(args)
    return subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        env=_env_for(name),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def run_seed(name):
    """Run scripts/seed.py against a chosen database."""
    cmd = [sys.executable, str(BASE_DIR / "scripts" / "seed.py")]
    return subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        env=_env_for(name),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


def prepare_db_at_0001(name):
    """Fresh database -> migrate booking 0001 -> seed legacy rows.

    Returns ``(snapshot, counts)`` read directly from PostgreSQL.  The snapshot
    is a list of ``(id, status)`` tuples ordered by id.
    """
    drop_create_db(name)
    proc = manage(name, "migrate", "booking", "0001", "--noinput")
    if proc.returncode != 0:
        raise AssertionError("migrate to 0001 failed: %s\n%s" % (proc.stdout, proc.stderr))
    seeded = run_seed(name)
    if seeded.returncode != 0:
        raise AssertionError("seed failed: %s\n%s" % (seeded.stdout, seeded.stderr))
    return snapshot(name), status_counts(name)


def snapshot(name):
    with pg_connect(name) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, status FROM booking_booking ORDER BY id")
            return [(row[0], row[1]) for row in cur.fetchall()]


def status_counts(name):
    with pg_connect(name) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, COUNT(*) FROM booking_booking GROUP BY status ORDER BY status")
            return {row[0]: row[1] for row in cur.fetchall()}


def applied_migrations(name):
    with pg_connect(name) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT app, name FROM django_migrations ORDER BY id")
            return [row[1] for row in cur.fetchall()]


def db_one(sql, params=()):
    with pg_connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def db_all(sql, params=()):
    with pg_connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def db_exec(sql, params=()):
    with pg_connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)


def attrs(html, name):
    """Return all values of ``name="..."`` attributes in an HTML document."""
    return re.findall(r'%s="([^"]*)"' % re.escape(name), html)


def floor_rows(html):
    """Parse report table rows into a dict keyed by floor code."""
    rows = {}
    pattern = re.compile(r"<tr ([^>]*data-floor-code=[^>]*)>")
    for match in pattern.finditer(html):
        fragment = match.group(1)
        code = re.search(r'data-floor-code="([^"]+)"', fragment).group(1)
        rows[code] = {
            "rooms": int(re.search(r'data-rooms="(\d+)"', fragment).group(1)),
            "bookings": int(re.search(r'data-bookings="(\d+)"', fragment).group(1)),
            "minutes": int(re.search(r'data-minutes="(\d+)"', fragment).group(1)),
            "occupancy": float(re.search(r'data-occupancy="([^"]+)"', fragment).group(1)),
        }
    return rows


def month_bounds():
    start = datetime(2026, 12, 1, tzinfo=LOCAL_ZONE)
    end = datetime(2027, 1, 1, tzinfo=LOCAL_ZONE)
    return start, end

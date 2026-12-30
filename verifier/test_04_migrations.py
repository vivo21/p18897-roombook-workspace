"""Reversible enum data migration checks (5 cases)."""
import hashlib
import os
import re
from pathlib import Path

from support import (
    BASE_DIR,
    applied_migrations,
    drop_create_db,
    manage,
    pg_connect,
    prepare_db_at_0001,
    snapshot,
    status_counts,
)

EXPECTED = {"active": 215, "canceled": 60, "legacy_done": 25}
RUN_PREFIX = re.sub(
    r"[^0-9A-Za-z_]",
    "_",
    os.environ.get("ROOMBOOK_VERIFY_DB") or os.environ.get("ROOMBOOK_DB_NAME") or "roombook_verify",
)
RUN_TAG = hashlib.sha1(RUN_PREFIX.encode("utf-8")).hexdigest()[:8]


def _migration_db(suffix):
    """Per-run database name so parallel verifier runs never collide."""
    return "%s_%s_%s" % (RUN_PREFIX[:44], RUN_TAG, suffix)


def _migrate(name, version):
    proc = manage(name, "migrate", "booking", version, "--noinput")
    assert proc.returncode == 0, "migrate %s failed: %s\n%s" % (version, proc.stdout, proc.stderr)
    return proc


def test_m01_forward_maps_legacy_done_to_done_with_same_counts():
    name = _migration_db("m01")
    original, counts = prepare_db_at_0001(name)
    assert len(original) == 300
    assert counts == EXPECTED, counts

    _migrate(name, "0002")
    after = status_counts(name)
    assert after.get("done") == 25, after
    assert after.get("legacy_done", 0) == 0, after
    assert after.get("active") == 215, after
    assert after.get("canceled") == 60, after
    assert sum(after.values()) == 300

    original_legacy_ids = {row[0] for row in original if row[1] == "legacy_done"}
    current = snapshot(name)
    done_ids = {row[0] for row in current if row[1] == "done"}
    assert done_ids == original_legacy_ids, "done rows must be exactly the 25 legacy_done rows"
    active_ids = {row[0] for row in original if row[1] == "active"}
    assert {row[0] for row in current if row[1] == "active"} == active_ids
    canceled_ids = {row[0] for row in original if row[1] == "canceled"}
    assert {row[0] for row in current if row[1] == "canceled"} == canceled_ids


def test_m02_reverse_restores_every_row():
    name = _migration_db("m02")
    original, _ = prepare_db_at_0001(name)
    _migrate(name, "0002")
    assert status_counts(name).get("done") == 25
    _migrate(name, "0001")
    restored = snapshot(name)
    assert restored == original, "reverse migration did not restore rows one by one"
    counts = status_counts(name)
    assert counts.get("legacy_done") == 25
    assert counts.get("done", 0) == 0


def test_m03_forward_reverse_forward_is_stable():
    name = _migration_db("m03")
    original, _ = prepare_db_at_0001(name)
    _migrate(name, "0002")
    first_forward = snapshot(name)
    assert status_counts(name).get("done") == 25

    _migrate(name, "0001")
    assert snapshot(name) == original
    _migrate(name, "0002")
    second_forward = snapshot(name)
    assert second_forward == first_forward
    assert status_counts(name).get("done") == 25

    _migrate(name, "0001")
    assert snapshot(name) == original
    _migrate(name, "0002")
    third_forward = snapshot(name)
    assert third_forward == first_forward
    assert status_counts(name).get("done") == 25


def test_m04_migration_file_exists_and_no_pending_changes():
    migration = BASE_DIR / "booking" / "migrations" / "0002_status_enum.py"
    assert migration.exists(), "booking/migrations/0002_status_enum.py is missing"
    name = _migration_db("m04")
    drop_create_db(name)
    proc = manage(name, "migrate", "--noinput")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0002_status_enum" in applied_migrations(name)
    check = manage(name, "makemigrations", "--check", "--dry-run")
    assert check.returncode == 0, "pending model changes: %s\n%s" % (check.stdout, check.stderr)


def test_m05_migrations_run_on_empty_database():
    name = _migration_db("m05")
    drop_create_db(name)
    proc = manage(name, "migrate", "--noinput")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    names = applied_migrations(name)
    assert "0001_initial" in names
    assert "0002_status_enum" in names, "0002_status_enum was not applied on an empty database"
    with pg_connect(name) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM booking_booking")
            assert cur.fetchone()[0] == 0
            cur.execute("SELECT COUNT(*) FROM booking_room")
            assert cur.fetchone()[0] == 0

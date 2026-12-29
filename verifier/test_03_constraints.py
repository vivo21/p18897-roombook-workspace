"""Database-level booking constraints (5 cases).

Every database constraint check uses the same ``room`` and the same
``start_at``; that makes the check agnostic to the chosen mechanism: a partial
unique index on (room, start_at) WHERE status='active' and a PostgreSQL
exclusion constraint on the time range both reject this direct duplicate.
"""
from datetime import datetime, timezone as dt_timezone

import pytest
from django.test import Client
from psycopg import errors as pg_errors

from support import LOCAL_ZONE, db_exec, db_one, pg_connect

PREFIX = "约束测试-"


def _dt(day, hour, minute=0):
    return datetime(2027, 5, day, hour, minute, tzinfo=LOCAL_ZONE)


def _insert(conn, title, room_id, start, end, status="active", employee_id=1):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO booking_booking "
            "(title, room_id, employee_id, start_at, end_at, status, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [title, room_id, employee_id, start, end, status, datetime.now(dt_timezone.utc)],
        )


def _cleanup():
    db_exec("DELETE FROM booking_booking WHERE title LIKE %s", (PREFIX + "%",))


def test_c01_same_room_same_slot_is_rejected_by_database():
    _cleanup()
    conn = pg_connect()
    try:
        _insert(conn, PREFIX + "c01-A", 1, _dt(10, 10), _dt(10, 11))
        with pytest.raises(pg_errors.IntegrityError):
            _insert(conn, PREFIX + "c01-B", 1, _dt(10, 10), _dt(10, 10, 30), employee_id=2)
    finally:
        conn.close()
        _cleanup()


def test_c02_canceled_booking_frees_the_slot_at_database_level():
    _cleanup()
    conn = pg_connect()
    try:
        _insert(conn, PREFIX + "c02-A", 1, _dt(11, 10), _dt(11, 11))
        with pytest.raises(pg_errors.IntegrityError):
            _insert(conn, PREFIX + "c02-pre", 1, _dt(11, 10), _dt(11, 10, 30), employee_id=2)
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE booking_booking SET status = 'canceled' WHERE title = %s",
                (PREFIX + "c02-A",),
            )
        _insert(conn, PREFIX + "c02-C", 1, _dt(11, 10), _dt(11, 11), employee_id=3)
        count = db_one(
            "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s AND status = 'active'",
            (PREFIX + "c02-%",),
        )[0]
        assert count == 1
    finally:
        conn.close()
        _cleanup()


def test_c03_cross_room_same_slot_does_not_conflict():
    _cleanup()
    conn = pg_connect()
    try:
        _insert(conn, PREFIX + "c03-A", 1, _dt(12, 10), _dt(12, 11))
        with pytest.raises(pg_errors.IntegrityError):
            _insert(conn, PREFIX + "c03-pre", 1, _dt(12, 10), _dt(12, 10, 30), employee_id=2)
        _insert(conn, PREFIX + "c03-C", 2, _dt(12, 10), _dt(12, 11), employee_id=3)
        count = db_one(
            "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s AND status = 'active' "
            "AND start_at = %s",
            (PREFIX + "c03-%", _dt(12, 10)),
        )[0]
        assert count == 2
    finally:
        conn.close()
        _cleanup()


def test_c04_adjacent_booking_does_not_conflict():
    _cleanup()
    conn = pg_connect()
    try:
        _insert(conn, PREFIX + "c04-A", 1, _dt(13, 10), _dt(13, 11))
        with pytest.raises(pg_errors.IntegrityError):
            _insert(conn, PREFIX + "c04-pre", 1, _dt(13, 10), _dt(13, 10, 30), employee_id=2)
        _insert(conn, PREFIX + "c04-C", 1, _dt(13, 11), _dt(13, 12), employee_id=3)
        count = db_one(
            "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s AND status = 'active'",
            (PREFIX + "c04-%",),
        )[0]
        assert count == 2
    finally:
        conn.close()
        _cleanup()


def test_c05_invalid_duration_returns_422():
    _cleanup()
    client = Client()
    short = client.post(
        "/bookings/create",
        {
            "title": PREFIX + "时长-短",
            "room": "1",
            "employee": "1",
            "start_at": "2027-05-14T10:00",
            "end_at": "2027-05-14T10:20",
        },
    )
    long = client.post(
        "/bookings/create",
        {
            "title": PREFIX + "时长-长",
            "room": "1",
            "employee": "1",
            "start_at": "2027-05-14T10:00",
            "end_at": "2027-05-14T15:00",
        },
    )
    assert short.status_code == 422
    assert long.status_code == 422
    assert db_one(
        "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s", (PREFIX + "%",)
    )[0] == 0
    _cleanup()

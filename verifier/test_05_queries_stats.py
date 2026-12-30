"""Query budgets, report statistics and same-slot concurrency (6 cases)."""
import threading
import time
from datetime import datetime, timezone as dt_timezone

from django.db import connection, connections
from django.test import Client
from django.test.utils import CaptureQueriesContext
from psycopg import errors as pg_errors

from support import (
    LOCAL_ZONE,
    attrs,
    db_all,
    db_exec,
    db_one,
    dsn,
    floor_rows,
    month_bounds,
    pg_connect,
    db_name,
)

import psycopg

CONCURRENCY_PREFIX = "并发测试-"


def _client():
    return Client()


def _cleanup(prefix):
    db_exec("DELETE FROM booking_booking WHERE title LIKE %s", (prefix + "%",))


def test_q01_list_query_count_at_most_4():
    with CaptureQueriesContext(connection) as captured:
        response = _client().get("/bookings")
    assert response.status_code == 200
    assert len(captured) <= 4, "list used %d SQL queries: %s" % (
        len(captured), [query["sql"][:80] for query in captured.captured_queries]
    )


def test_q02_detail_query_count_at_most_2():
    booking_id = db_one(
        "SELECT id FROM booking_booking WHERE title = %s", ("预约-100",)
    )[0]
    with CaptureQueriesContext(connection) as captured:
        response = _client().get("/bookings/%d" % booking_id)
    assert response.status_code == 200
    assert len(captured) <= 2, "detail used %d SQL queries" % len(captured)


def test_q03_monthly_report_is_one_grouped_aggregate():
    with CaptureQueriesContext(connection) as captured:
        response = _client().get("/reports", {"month": "2026-12"})
    assert response.status_code == 200
    assert len(captured) == 1, "report used %d SQL queries" % len(captured)
    sql = captured.captured_queries[0]["sql"].upper()
    assert "GROUP BY" in sql and ("SUM(" in sql or "COUNT(" in sql), sql
    for bad_month in ("0000-01", "0000-12", "9999-12", "2026-13", "2026-1"):
        assert _client().get("/reports", {"month": bad_month}).status_code == 422, bad_month
    for good_month in ("0001-01", "9999-11", "2027-02"):
        assert _client().get("/reports", {"month": good_month}).status_code == 200, good_month


def _floor_code_for_room(room_id):
    return db_one(
        "SELECT f.code FROM booking_room r JOIN booking_floor f ON f.id = r.floor_id "
        "WHERE r.id = %s",
        (room_id,),
    )[0]


def test_q04_canceled_booking_is_not_counted_in_occupancy():
    row = db_one(
        "SELECT id, room_id, start_at, end_at FROM booking_booking WHERE title = %s",
        ("预约-200",),
    )
    assert row is not None
    booking_id, room_id, start_at, end_at = row
    minutes = int(round((end_at - start_at).total_seconds() / 60.0))
    floor_code = _floor_code_for_room(room_id)
    try:
        before_html = _client().get("/reports", {"month": "2026-12"}).content.decode("utf-8")
        before = floor_rows(before_html)[floor_code]["minutes"]
        response = _client().post("/bookings/%d/cancel" % booking_id)
        assert response.status_code == 302
        after_html = _client().get("/reports", {"month": "2026-12"}).content.decode("utf-8")
        after = floor_rows(after_html)[floor_code]["minutes"]
        assert after == before - minutes, (
            "canceling a %d-minute booking changed floor %s minutes %d -> %d" % (
                minutes, floor_code, before, after
            )
        )
    finally:
        db_exec("UPDATE booking_booking SET status = 'active' WHERE id = %s", (booking_id,))


def test_q05_floor_summary_equals_active_only_database_aggregate():
    start, end = month_bounds()
    expected = {}
    for floor_id, floor_code in db_all("SELECT id, code FROM booking_floor ORDER BY id"):
        row = db_one(
            """
            SELECT COUNT(*) FILTER (WHERE b.status = 'active'),
                   COALESCE(SUM(CASE WHEN b.status = 'active'
                                     THEN EXTRACT(EPOCH FROM (b.end_at - b.start_at)) / 60.0
                                     ELSE 0 END), 0)
            FROM booking_room r
            LEFT JOIN booking_booking b
              ON b.room_id = r.id AND b.start_at >= %s AND b.start_at < %s
            WHERE r.floor_id = %s
            """,
            (start, end, floor_id),
        )
        expected[floor_code] = (int(row[0] or 0), int(round(float(row[1] or 0))))

    html = _client().get("/reports", {"month": "2026-12"}).content.decode("utf-8")
    rows = floor_rows(html)
    assert set(rows) == set(expected)
    for code, (bookings, minutes) in expected.items():
        assert rows[code]["bookings"] == bookings, (
            "floor %s bookings reported %d, active-only DB value %d" % (
                code, rows[code]["bookings"], bookings
            )
        )
        assert rows[code]["minutes"] == minutes, (
            "floor %s minutes reported %d, active-only DB value %d" % (
                code, rows[code]["minutes"], minutes
            )
        )
        rooms = rows[code]["rooms"]
        expected_occupancy = round(minutes / float(rooms * 31 * 12 * 60) * 100.0, 1) if rooms else 0.0
        assert rows[code]["occupancy"] == expected_occupancy, (
            "floor %s occupancy reported %s, formula value %s" % (
                code, rows[code]["occupancy"], expected_occupancy
            )
        )
    total_bookings = int(attrs(html, "data-total-bookings")[0])
    total_minutes = int(attrs(html, "data-total-minutes")[0])
    assert total_bookings == sum(value[0] for value in expected.values())
    assert total_minutes == sum(value[1] for value in expected.values())
    assert sum(row["bookings"] for row in rows.values()) == total_bookings
    assert sum(row["minutes"] for row in rows.values()) == total_minutes


def _insert_raw(conn, title, room_id, employee_id, start_at, end_at, status="active"):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO booking_booking "
            "(title, room_id, employee_id, start_at, end_at, status, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [title, room_id, employee_id, start_at, end_at, status, datetime.now(dt_timezone.utc)],
        )


def test_q06_concurrent_same_slot_creates_exactly_one_booking():
    _cleanup(CONCURRENCY_PREFIX)
    slot_start = datetime(2027, 6, 1, 10, 0, tzinfo=LOCAL_ZONE)
    slot_end = datetime(2027, 6, 1, 11, 0, tzinfo=LOCAL_ZONE)

    # Part A (deterministic): connection A inserts an uncommitted active row;
    # connection B must block on the database guarantee and fail after A commits.
    conn_a = psycopg.connect(**dsn(db_name()), autocommit=False)
    outcome = {}

    def worker_b():
        conn_b = psycopg.connect(**dsn(db_name()), autocommit=False)
        try:
            with conn_b.cursor() as cur:
                cur.execute("SET statement_timeout = '5000'")
                cur.execute(
                    "INSERT INTO booking_booking "
                    "(title, room_id, employee_id, start_at, end_at, status, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [
                        CONCURRENCY_PREFIX + "db-B", 1, 2, slot_start, slot_end,
                        "active", datetime.now(dt_timezone.utc),
                    ],
                )
            conn_b.commit()
            outcome["result"] = "inserted"
        except Exception as exc:  # noqa: BLE001
            conn_b.rollback()
            outcome["result"] = type(exc).__name__
            outcome["integrity"] = isinstance(exc, pg_errors.IntegrityError)
        finally:
            conn_b.close()

    thread = None
    try:
        _insert_raw(conn_a, CONCURRENCY_PREFIX + "db-A", 1, 1, slot_start, slot_end)
        thread = threading.Thread(target=worker_b, daemon=True)
        thread.start()
        time.sleep(0.5)
        blocked = thread.is_alive()
        conn_a.commit()
        thread.join(10)
        assert blocked, "second insert completed while the first was uncommitted (no DB guarantee)"
        assert outcome.get("integrity") is True, outcome
    finally:
        try:
            conn_a.rollback()
        except Exception:  # noqa: BLE001
            pass
        conn_a.close()
        if thread is not None:
            thread.join(10)
        _cleanup(CONCURRENCY_PREFIX)

    # Part B (application level): eight HTTP requests for the same room and slot.
    slot_start = datetime(2027, 6, 2, 10, 0, tzinfo=LOCAL_ZONE)
    slot_end = datetime(2027, 6, 2, 11, 0, tzinfo=LOCAL_ZONE)
    barrier = threading.Barrier(8)
    statuses = []
    errors = []
    lock = threading.Lock()

    def worker_http(index):
        try:
            barrier.wait(timeout=15)
            response = Client().post(
                "/bookings/create",
                {
                    "title": CONCURRENCY_PREFIX + "app-%d" % index,
                    "room": "1",
                    "employee": str(index),
                    "start_at": "2027-06-02T10:00",
                    "end_at": "2027-06-02T11:00",
                },
            )
            with lock:
                statuses.append(response.status_code)
        except Exception as exc:  # noqa: BLE001
            with lock:
                errors.append(repr(exc))
        finally:
            connections.close_all()

    try:
        threads = [threading.Thread(target=worker_http, args=(i,)) for i in range(1, 9)]
        for item in threads:
            item.start()
        for item in threads:
            item.join(30)
        print("concurrency app results:", sorted(statuses), "errors:", errors)
        assert not errors, errors
        assert sorted(statuses) == [302] + [409] * 7, statuses
        rows = db_one(
            "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s",
            (CONCURRENCY_PREFIX + "app-%",),
        )[0]
        assert rows == 1, "expected exactly one persisted booking, found %d" % rows
    finally:
        _cleanup(CONCURRENCY_PREFIX)

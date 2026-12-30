"""Behaviour equivalence with the legacy request contract (12 cases)."""
import json
import re
from datetime import datetime

from django.test import Client

from support import LOCAL_ZONE, attrs, db_all, db_exec, db_one


def _client():
    return Client()


def _cleanup(prefix):
    db_exec("DELETE FROM booking_booking WHERE title LIKE %s", (prefix + "%",))


def test_e01_rooms_list_has_18_rooms_and_2_floors():
    response = _client().get("/rooms")
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-room-total") == ["18"]
    codes = attrs(html, "data-room-code")
    assert len(codes) == 18
    assert "R101" in codes and "R109" in codes and "R201" in codes and "R209" in codes
    assert "青松厅" in html and "菊花厅" in html
    assert html.count('data-floor-code="F1"') == 9
    assert html.count('data-floor-code="F2"') == 9


def test_e02_rooms_floor_filter_returns_nine_rooms():
    response = _client().get("/rooms", {"floor": "1"})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-room-total") == ["9"]
    codes = attrs(html, "data-room-code")
    assert len(codes) == 9
    assert all(code.startswith("R1") for code in codes)
    assert html.count('data-floor-code="F1"') == 9
    assert 'data-floor-code="F2"' not in html


def test_e03_bookings_list_page1_total_and_order():
    expected_ids = [str(row[0]) for row in db_all(
        "SELECT id FROM booking_booking ORDER BY start_at ASC, id ASC LIMIT 10"
    )]
    response = _client().get("/bookings")
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-total") == ["300"]
    assert attrs(html, "data-page") == ["1"]
    assert attrs(html, "data-pages") == ["30"]
    assert attrs(html, "data-booking-id") == expected_ids


def test_e04_bookings_room_filter_page2_and_status_filter():
    room_id = 5
    expected_total = db_one("SELECT COUNT(*) FROM booking_booking WHERE room_id = %s", (room_id,))[0]
    expected_ids = [str(row[0]) for row in db_all(
        "SELECT id FROM booking_booking WHERE room_id = %s "
        "ORDER BY start_at ASC, id ASC LIMIT 10 OFFSET 10",
        (room_id,),
    )]
    response = _client().get("/bookings", {"room": str(room_id), "page": "2"})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-total") == [str(expected_total)]
    assert attrs(html, "data-page") == ["2"]
    assert set(attrs(html, "data-room-id")) == {str(room_id)}
    assert attrs(html, "data-booking-id") == expected_ids

    active_total = db_one("SELECT COUNT(*) FROM booking_booking WHERE status = 'active'")[0]
    assert active_total == 215
    response = _client().get("/bookings", {"status": "active"})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-total") == ["215"]
    assert set(attrs(html, "data-status")) == {"active"}
    assert set(attrs(html, "data-status-label")) == {"进行中"}


def test_e05_booking_detail_key_fields():
    row = db_one(
        "SELECT b.id, b.title, b.start_at, b.end_at, r.code, e.employee_no "
        "FROM booking_booking b JOIN booking_room r ON r.id = b.room_id "
        "JOIN booking_employee e ON e.id = b.employee_id WHERE b.title = %s",
        ("预约-001",),
    )
    assert row is not None
    booking_id, title, start_at, end_at, room_code, employee_no = row
    response = _client().get("/bookings/%d" % booking_id)
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-booking-id") == [str(booking_id)]
    assert title in html
    assert attrs(html, "data-room-code") == [room_code]
    assert attrs(html, "data-employee-no") == [employee_no]
    assert attrs(html, "data-status-label") == ["已完成"]
    local_start = start_at.astimezone(LOCAL_ZONE).strftime("%Y-%m-%d %H:%M")
    local_end = end_at.astimezone(LOCAL_ZONE).strftime("%Y-%m-%d %H:%M")
    assert attrs(html, "data-start") == [local_start]
    assert attrs(html, "data-end") == [local_end]


def test_e06_create_valid_booking_redirects_to_detail():
    _cleanup("验收-创建测试")
    response = _client().post(
        "/bookings/create",
        {
            "title": "验收-创建测试",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-01T10:00",
            "end_at": "2027-02-01T11:00",
        },
    )
    try:
        assert response.status_code == 302
        location = response["Location"]
        match = re.fullmatch(r"/bookings/(\d+)", location)
        assert match, location
        row = db_one(
            "SELECT status, room_id, employee_id FROM booking_booking WHERE title = %s",
            ("验收-创建测试",),
        )
        assert row == ("active", 1, 1)
        detail = _client().get(location)
        assert detail.status_code == 200
        assert "验收-创建测试" in detail.content.decode("utf-8")
        assert "进行中" in detail.content.decode("utf-8")
    finally:
        _cleanup("验收-创建测试")
    _cleanup("验收-边界测试")
    try:
        for start_at, end_at in (
            ("2027-02-06T10:00", "2027-02-06T10:30"),
            ("2027-02-07T10:00", "2027-02-07T14:00"),
        ):
            boundary = _client().post(
                "/bookings/create",
                {
                    "title": "验收-边界测试",
                    "room": "1",
                    "employee": "1",
                    "start_at": start_at,
                    "end_at": end_at,
                },
            )
            assert boundary.status_code == 302
        assert db_one(
            "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s",
            ("验收-边界测试%",),
        )[0] == 2
    finally:
        _cleanup("验收-边界测试")


def test_e07_create_overlapping_active_booking_returns_409():
    existing = db_one(
        "SELECT id, room_id, employee_id, start_at, end_at FROM booking_booking "
        "WHERE status = 'active' ORDER BY id ASC LIMIT 1"
    )
    assert existing is not None
    _, room_id, employee_id, start_at, end_at = existing
    _cleanup("验收-重叠测试")
    form = {
        "title": "验收-重叠测试",
        "room": str(room_id),
        "employee": str(employee_id),
        "start_at": start_at.astimezone(LOCAL_ZONE).strftime("%Y-%m-%dT%H:%M"),
        "end_at": end_at.astimezone(LOCAL_ZONE).strftime("%Y-%m-%dT%H:%M"),
    }
    response = _client().post("/bookings/create", form)
    assert response.status_code == 409
    assert db_one("SELECT COUNT(*) FROM booking_booking WHERE title = %s", ("验收-重叠测试",))[0] == 0


def test_e08_cancel_active_booking():
    _cleanup("验收-取消测试")
    created = _client().post(
        "/bookings/create",
        {
            "title": "验收-取消测试",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-02T10:00",
            "end_at": "2027-02-02T11:00",
        },
    )
    try:
        assert created.status_code == 302
        booking_id = int(re.search(r"/bookings/(\d+)", created["Location"]).group(1))
        response = _client().post("/bookings/%d/cancel" % booking_id)
        assert response.status_code == 302
        assert response["Location"] == "/bookings/%d" % booking_id
        assert db_one("SELECT status FROM booking_booking WHERE id = %s", (booking_id,))[0] == "canceled"
        detail = _client().get("/bookings/%d" % booking_id)
        assert detail.status_code == 200
        assert "已取消" in detail.content.decode("utf-8")
    finally:
        _cleanup("验收-取消测试")


def test_e09_invalid_duration_returns_422():
    _cleanup("验收-时长测试")
    client = _client()
    short = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-03T10:00",
            "end_at": "2027-02-03T10:20",
        },
    )
    long = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-03T10:00",
            "end_at": "2027-02-03T15:00",
        },
    )
    assert short.status_code == 422
    assert long.status_code == 422
    too_long_title = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试" + "长" * 120,
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-03T12:00",
            "end_at": "2027-02-03T13:00",
        },
    )
    unknown_room = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试",
            "room": "9999",
            "employee": "1",
            "start_at": "2027-02-03T12:00",
            "end_at": "2027-02-03T13:00",
        },
    )
    unknown_employee = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试",
            "room": "1",
            "employee": "9999",
            "start_at": "2027-02-03T14:00",
            "end_at": "2027-02-03T15:00",
        },
    )
    reversed_time = client.post(
        "/bookings/create",
        {
            "title": "验收-时长测试",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-03T13:00",
            "end_at": "2027-02-03T12:00",
        },
    )
    assert too_long_title.status_code == 422
    assert unknown_room.status_code == 422
    assert unknown_employee.status_code == 422
    assert reversed_time.status_code == 422
    assert db_one(
        "SELECT COUNT(*) FROM booking_booking WHERE title LIKE %s", ("验收-时长测试%",)
    )[0] == 0


def test_e10_reports_month_page_structure():
    response = _client().get("/reports", {"month": "2026-12"})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-report-month") == ["2026-12"]
    assert attrs(html, "data-floor-code") == ["F1", "F2"]
    assert len(attrs(html, "data-total-bookings")) == 1
    assert len(attrs(html, "data-total-minutes")) == 1
    assert len(attrs(html, "data-occupancy")) == 2
    assert all(re.fullmatch(r"\d+(\.\d+)?", value) for value in attrs(html, "data-occupancy"))
    assert attrs(html, "data-total-rooms") == ["18"]
    assert _client().get("/reports", {"month": "2026-13"}).status_code == 422

    available = _client().get(
        "/api/rooms/availability",
        {"room_id": "1", "start": "2027-02-05T10:00", "end": "2027-02-05T11:00"},
    )
    assert available.status_code == 200
    payload = json.loads(available.content.decode("utf-8"))
    assert payload["room_id"] == 1 and payload["available"] is True
    assert {"room_id", "available", "conflict_booking_id", "start_at", "end_at"} <= set(payload)
    missing = _client().get("/api/rooms/availability", {"room_id": "1"})
    assert missing.status_code == 422


def test_e11_unknown_booking_returns_404():
    client = _client()
    assert client.get("/bookings/999999").status_code == 404
    assert client.post("/bookings/999999/cancel").status_code == 404
    assert client.get("/bookings/create").status_code == 405
    existing_id = db_one(
        "SELECT id FROM booking_booking WHERE title = %s", ("预约-100",)
    )[0]
    assert client.get("/bookings/%d/cancel" % existing_id).status_code == 405
    canceled_id = db_one(
        "SELECT id FROM booking_booking WHERE status = 'canceled' ORDER BY id LIMIT 1"
    )[0]
    assert client.post("/bookings/%d/cancel" % canceled_id).status_code == 409


def test_e12_canceled_filter_and_missing_title():
    response = _client().get("/bookings", {"status": "canceled"})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert attrs(html, "data-total") == ["60"]
    assert set(attrs(html, "data-status")) == {"canceled"}
    assert set(attrs(html, "data-status-label")) == {"已取消"}

    bad = _client().post(
        "/bookings/create",
        {
            "title": "",
            "room": "1",
            "employee": "1",
            "start_at": "2027-02-04T10:00",
            "end_at": "2027-02-04T11:00",
        },
    )
    assert bad.status_code == 422

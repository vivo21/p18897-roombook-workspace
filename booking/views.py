"""Legacy roombook views (baseline).

This module intentionally keeps every database access inline with
``cursor.execute`` and keeps the booking status as a free-form string.  The
refactoring task is to move business rules into ``booking/services/booking.py``,
replace the raw SQL with the ORM, introduce a ``TextChoices`` status enum with a
reversible ``0002_status_enum`` data migration, and enforce overlap safety in
the database.  Until then the page contract below is the reference behaviour.
"""
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db import connection, transaction
from django.http import Http404, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .services.notify import cancel_notice

LOCAL_ZONE = ZoneInfo("Asia/Shanghai")
PAGE_SIZE = 10
WORK_HOURS_PER_DAY = 12
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 240

STATUS_LABELS = {
    "active": "进行中",
    "done": "已完成",
    "legacy_done": "已完成",
    "canceled": "已取消",
}
VALID_STATUSES = {"active", "done", "canceled", "legacy_done"}
ACTIVE_STATUS = "active"
CANCELED_STATUS = "canceled"
LEGACY_DONE_STATUS = "legacy_done"
DONE_STATUS = "done"


@dataclass
class CreatePayload:
    """Validated input of the legacy create form (plain values, no ORM)."""

    title: str
    room_id: int
    employee_id: int
    start_at: datetime
    end_at: datetime


@dataclass
class CreateError:
    """Validation failure returned by the legacy create form parser."""

    code: str
    message: str
    http_status: int = 422


def _format_local(value):
    """Render a stored timestamp in Asia/Shanghai for templates."""
    if value is None:
        return ""
    if timezone.is_naive(value):
        value = value.replace(tzinfo=dt_timezone.utc)
    return timezone.localtime(value, LOCAL_ZONE).strftime("%Y-%m-%d %H:%M")


def _format_local_iso(value):
    """Render a timestamp in ISO form for the small JSON availability call."""
    if value is None:
        return ""
    if timezone.is_naive(value):
        value = value.replace(tzinfo=dt_timezone.utc)
    return timezone.localtime(value, LOCAL_ZONE).isoformat()


def _status_label(value):
    """Map any stored status string to its Chinese display label."""
    return STATUS_LABELS.get(value, value)


def _is_active(status):
    """Legacy helper comparing the raw string column with a literal."""
    return status == "active"


def _parse_local_datetime(value):
    """Parse a form/query datetime and attach the Asia/Shanghai zone.

    The form accepts both ``YYYY-MM-DDTHH:MM`` and ``YYYY-MM-DD HH:MM``.
    Empty or malformed values return ``None`` so callers can produce a 422
    instead of a server error.  An explicit offset in the input is converted to
    the local zone; a naive value is interpreted as local wall-clock time.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace(" ", "T")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=LOCAL_ZONE)
    return parsed.astimezone(LOCAL_ZONE)


def _parse_positive_int(raw):
    """Return a positive integer or ``None`` for malformed query values."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text.isdigit():
        return None
    value = int(text)
    return value if value > 0 else None


def _parse_month_range(raw):
    """Parse ``YYYY-MM`` into ``(month_label, start, end)`` or ``None``.

    The end boundary is the first instant of the next month in the local zone,
    so a query uses half-open ``start_at >= start AND start_at < end``.  This
    keeps bookings that start on the last day of the month in the right bucket
    and never includes a booking from the following month.
    """
    text = (raw or "").strip()
    if not text:
        today = timezone.localdate()
        text = "%04d-%02d" % (today.year, today.month)
    parts = text.split("-")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    if len(parts[0]) != 4 or len(parts[1]) != 2:
        return None
    year = int(parts[0])
    month = int(parts[1])
    if month < 1 or month > 12:
        return None
    start = datetime(year, month, 1, tzinfo=LOCAL_ZONE)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=LOCAL_ZONE)
    else:
        end = datetime(year, month + 1, 1, tzinfo=LOCAL_ZONE)
    label = "%04d-%02d" % (year, month)
    return label, start, end


def _month_day_count(month_start, month_end):
    """Number of calendar days covered by a month range."""
    delta = month_end - month_start
    return max(1, int(round(delta.total_seconds() / 86400.0)))


def _occupancy_percent(minutes, rooms, days):
    """Occupancy rate with a 12-hour bookable day per room."""
    denominator = rooms * days * WORK_HOURS_PER_DAY * 60
    if denominator <= 0:
        return 0.0
    return round((float(minutes) / float(denominator)) * 100.0, 1)


def _html_error(message, status):
    """Small HTML error body shared by the legacy write endpoints."""
    body = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        "<title>请求失败</title></head><body>"
        '<p data-error="%s">%s</p></body></html>' % (status, message)
    )
    return HttpResponse(body, status=status, content_type="text/html; charset=utf-8")


def home_view(request):
    """The landing page simply sends the visitor to the room list."""
    return redirect("/rooms")


def _room_rows(floor_id=None):
    """Read rooms joined with their floor, optionally filtered by floor id.

    The legacy implementation keeps the join in raw SQL.  Room rows are plain
    dictionaries so the template only needs attribute-style lookups.
    """
    sql = (
        "SELECT r.id, r.code, r.name, r.floor_id, f.code, f.name, r.capacity, r.equipment "
        "FROM booking_room r JOIN booking_floor f ON f.id = r.floor_id"
    )
    params = []
    if floor_id is not None:
        sql += " WHERE r.floor_id = %s"
        params.append(floor_id)
    sql += " ORDER BY f.id, r.code"
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        raw = cursor.fetchall()
    rows = []
    for item in raw:
        rows.append(
            {
                "id": item[0],
                "code": item[1],
                "name": item[2],
                "floor_id": item[3],
                "floor_code": item[4],
                "floor_name": item[5],
                "capacity": item[6],
                "equipment": item[7],
            }
        )
    return rows


def rooms_view(request):
    """GET /rooms: all meeting rooms, with optional ``?floor=<id>`` filter."""
    floor_raw = request.GET.get("floor", "").strip()
    floor_id = int(floor_raw) if floor_raw.isdigit() else None
    rooms = _room_rows(floor_id)
    return render(request, "booking/rooms.html", {"rooms": rooms})


def _booking_filter_clause(room_raw, status_raw):
    """Build the shared WHERE fragment for the legacy list query."""
    where = ["1=1"]
    params = []
    room_id = _parse_positive_int(room_raw)
    if room_id is not None:
        where.append("b.room_id = %s")
        params.append(room_id)
    status = (status_raw or "").strip()
    if status:
        where.append("b.status = %s")
        params.append(status)
    return " AND ".join(where), params


def _booking_row_by_id(cursor, booking_id):
    """Fetch one booking row with the legacy raw query."""
    cursor.execute(
        "SELECT b.id, b.title, b.room_id, b.employee_id, b.start_at, b.end_at, b.status "
        "FROM booking_booking b WHERE b.id = %s",
        [booking_id],
    )
    return cursor.fetchone()


def _booking_dict_from_row(cursor, row):
    """Expand a booking row into the template shape.

    This helper is the source of the baseline N+1 problem on purpose: for every
    row it re-reads the room, its floor and the employee with three extra
    queries.  The list page calls it once per displayed booking.
    """
    booking_id, title, room_id, employee_id, start_at, end_at, status = row
    cursor.execute(
        "SELECT r.code, r.name, r.floor_id FROM booking_room r WHERE r.id = %s",
        [room_id],
    )
    room = cursor.fetchone()
    cursor.execute("SELECT f.name FROM booking_floor f WHERE f.id = %s", [room[2]])
    floor_name_row = cursor.fetchone()
    cursor.execute(
        "SELECT e.employee_no, e.name, e.email FROM booking_employee e WHERE e.id = %s",
        [employee_id],
    )
    employee = cursor.fetchone()
    return {
        "id": booking_id,
        "title": title,
        "room_id": room_id,
        "room_code": room[0],
        "room_name": room[1],
        "floor_name": floor_name_row[0],
        "employee_id": employee_id,
        "employee_no": employee[0],
        "employee_name": employee[1],
        "employee_email": employee[2],
        "start_at": start_at,
        "end_at": end_at,
        "start_display": _format_local(start_at),
        "end_display": _format_local(end_at),
        "status": status,
        "status_label": _status_label(status),
    }


def bookings_view(request):
    """GET /bookings: paginated list with room/status filters.

    Legacy defects kept here on purpose: the page count query plus the page
    query are followed by three extra queries for every one of the ten rows, so
    a single list request runs far more than the four-query budget.
    """
    room_raw = request.GET.get("room", "")
    status_raw = request.GET.get("status", "")
    page_raw = request.GET.get("page", "1")
    page = _parse_positive_int(page_raw) or 1
    where_sql, params = _booking_filter_clause(room_raw, status_raw)

    with connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM booking_booking b WHERE " + where_sql, params)
        total = cursor.fetchone()[0]
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        if page > pages:
            page = pages
        offset = (page - 1) * PAGE_SIZE
        cursor.execute(
            "SELECT b.id, b.title, b.room_id, b.employee_id, b.start_at, b.end_at, b.status "
            "FROM booking_booking b WHERE " + where_sql + " "
            "ORDER BY b.start_at ASC, b.id ASC LIMIT %s OFFSET %s",
            params + [PAGE_SIZE, offset],
        )
        raw_rows = cursor.fetchall()
        bookings = []
        for row in raw_rows:
            bookings.append(_booking_dict_from_row(cursor, row))

    prev_page = page - 1 if page > 1 else None
    next_page = page + 1 if page < pages else None
    context = {
        "bookings": bookings,
        "total": total,
        "page": page,
        "pages": pages,
        "prev_page": prev_page,
        "next_page": next_page,
    }
    return render(request, "booking/bookings.html", context)


def booking_detail_view(request, booking_id):
    """GET /bookings/<id>: one booking, or 404.

    The detail page performs four queries in the baseline: the booking itself,
    the room, the floor and the employee.  The target budget is at most two.
    """
    with connection.cursor() as cursor:
        row = _booking_row_by_id(cursor, booking_id)
        if row is None:
            raise Http404("预约不存在")
        booking = _booking_dict_from_row(cursor, row)
    return render(request, "booking/booking_detail.html", {"b": booking})


def _validate_create_payload(request):
    """Parse and validate the legacy booking create form.

    Returns ``(payload, None)`` on success or ``(None, CreateError)``.  The
    validation rules are part of the public contract: title required and at
    most 120 characters, room and employee must exist, start before end and the
    duration must be between 30 and 240 minutes.  A violation always produces
    HTTP 422 and never touches the bookings table.
    """
    title = (request.POST.get("title") or "").strip()
    if not title:
        return None, CreateError("title_required", "预约标题不能为空", 422)
    if len(title) > 120:
        return None, CreateError("title_too_long", "预约标题不能超过 120 个字符", 422)

    room_id = _parse_positive_int(request.POST.get("room"))
    if room_id is None:
        return None, CreateError("room_invalid", "会议室参数不合法", 422)

    employee_id = _parse_positive_int(request.POST.get("employee"))
    if employee_id is None:
        return None, CreateError("employee_invalid", "预约人参数不合法", 422)

    start_at = _parse_local_datetime(request.POST.get("start_at"))
    end_at = _parse_local_datetime(request.POST.get("end_at"))
    if start_at is None or end_at is None:
        return None, CreateError("time_invalid", "开始或结束时间格式不合法", 422)
    if end_at <= start_at:
        return None, CreateError("time_order", "结束时间必须晚于开始时间", 422)

    duration_minutes = int((end_at - start_at).total_seconds() // 60)
    if duration_minutes < MIN_DURATION_MINUTES:
        return None, CreateError("duration_short", "预约时长不能少于 30 分钟", 422)
    if duration_minutes > MAX_DURATION_MINUTES:
        return None, CreateError("duration_long", "预约时长不能超过 240 分钟", 422)

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM booking_room WHERE id = %s", [room_id])
        if cursor.fetchone() is None:
            return None, CreateError("room_not_found", "会议室不存在", 422)
        cursor.execute("SELECT 1 FROM booking_employee WHERE id = %s", [employee_id])
        if cursor.fetchone() is None:
            return None, CreateError("employee_not_found", "预约人不存在", 422)

    payload = CreatePayload(
        title=title,
        room_id=room_id,
        employee_id=employee_id,
        start_at=start_at,
        end_at=end_at,
    )
    return payload, None


def _overlap_booking_id(cursor, room_id, start_at, end_at, exclude_id=None):
    """Return the id of an active booking in ``room_id`` overlapping the slot.

    The interval test is half-open: ``existing.start < new.end`` and
    ``existing.end > new.start``.  Therefore two adjacent bookings (one ending
    exactly when the next starts) never conflict.  Only active bookings block
    the slot; canceled and completed bookings are ignored.
    """
    sql = (
        "SELECT b.id FROM booking_booking b "
        "WHERE b.room_id = %s AND b.status = 'active' "
        "AND b.start_at < %s AND b.end_at > %s"
    )
    params = [room_id, end_at, start_at]
    if exclude_id is not None:
        sql += " AND b.id <> %s"
        params.append(exclude_id)
    sql += " ORDER BY b.id ASC LIMIT 1"
    cursor.execute(sql, params)
    row = cursor.fetchone()
    return row[0] if row else None


def booking_create_view(request):
    """POST /bookings/create: validate, check overlap, insert, redirect.

    The baseline only performs a check-then-insert inside a transaction with no
    row lock and no database uniqueness backstop.  Two concurrent requests for
    the same room and slot can both pass the overlap query before either one
    inserts.  That race is one of the defects the refactor must remove.
    """
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    payload, error = _validate_create_payload(request)
    if error is not None:
        return _html_error(error.message, error.http_status)

    with transaction.atomic():
        with connection.cursor() as cursor:
            conflict_id = _overlap_booking_id(
                cursor, payload.room_id, payload.start_at, payload.end_at
            )
            if conflict_id is not None:
                return _html_error(
                    "该会议室在所选时段已有预约（编号 %s）" % conflict_id, 409
                )
            cursor.execute(
                "INSERT INTO booking_booking "
                "(title, room_id, employee_id, start_at, end_at, status, created_at) "
                "VALUES (%s, %s, %s, %s, %s, 'active', %s) RETURNING id",
                [
                    payload.title,
                    payload.room_id,
                    payload.employee_id,
                    payload.start_at,
                    payload.end_at,
                    timezone.now(),
                ],
            )
            new_id = cursor.fetchone()[0]
    return redirect("/bookings/%s" % new_id)


def booking_cancel_view(request, booking_id):
    """POST /bookings/<id>/cancel: active booking becomes canceled."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT b.title, b.status, e.email FROM booking_booking b "
            "JOIN booking_employee e ON e.id = b.employee_id WHERE b.id = %s",
            [booking_id],
        )
        row = cursor.fetchone()
        if row is None:
            raise Http404("预约不存在")
        if not _is_active(row[1]):
            return _html_error("只有进行中的预约可以取消", 409)
        cursor.execute(
            "UPDATE booking_booking SET status = 'canceled' "
            "WHERE id = %s AND status = 'active'",
            [booking_id],
        )

    notice = {
        "title": row[0],
        "employee_email": row[2],
    }
    cancel_notice(notice)
    return redirect("/bookings/%s" % booking_id)


def _floor_rows(cursor):
    """Read the two floors in display order."""
    cursor.execute("SELECT id, code, name FROM booking_floor ORDER BY id")
    return cursor.fetchall()


def _floor_room_count(cursor, floor_id):
    """Count the rooms on a floor (legacy one query per floor)."""
    cursor.execute("SELECT COUNT(*) FROM booking_room WHERE floor_id = %s", [floor_id])
    return cursor.fetchone()[0]


def _floor_booking_summary(cursor, floor_id, month_start, month_end):
    """Aggregate one floor's bookings for a month using raw SQL.

    Legacy defect kept on purpose: ``status <> 'canceled'`` counts completed
    and legacy_done bookings towards occupancy.  The target contract is that
    only active bookings occupy a room; done/legacy_done/canceled never count.
    The page still shows a single coherent number by floor, which is why the
    bug only becomes visible when compared with the active-only definition.
    """
    cursor.execute(
        "SELECT COUNT(*), COALESCE(SUM(EXTRACT(EPOCH FROM (b.end_at - b.start_at)) / 60.0), 0) "
        "FROM booking_booking b JOIN booking_room r ON r.id = b.room_id "
        "WHERE r.floor_id = %s AND b.start_at >= %s AND b.start_at < %s "
        "AND b.status <> 'canceled'",
        [floor_id, month_start, month_end],
    )
    count, minutes = cursor.fetchone()
    return int(count or 0), int(round(float(minutes or 0)))


def _build_report_rows(cursor, month_start, month_end):
    """Assemble the per-floor rows and totals for the legacy report.

    One query reads the floors, then each floor costs two more queries (room
    count plus booking aggregate).  The target version computes everything with
    a single grouped aggregate query.
    """
    days = _month_day_count(month_start, month_end)
    rows = []
    total_rooms = 0
    total_bookings = 0
    total_minutes = 0
    for floor_id, floor_code, floor_name in _floor_rows(cursor):
        room_count = _floor_room_count(cursor, floor_id)
        booking_count, minutes = _floor_booking_summary(
            cursor, floor_id, month_start, month_end
        )
        occupancy = _occupancy_percent(minutes, room_count, days)
        rows.append(
            {
                "floor_id": floor_id,
                "floor_code": floor_code,
                "floor_name": floor_name,
                "rooms": room_count,
                "bookings": booking_count,
                "minutes": minutes,
                "occupancy": occupancy,
            }
        )
        total_rooms += room_count
        total_bookings += booking_count
        total_minutes += minutes
    totals = {
        "rooms": total_rooms,
        "bookings": total_bookings,
        "minutes": total_minutes,
        "occupancy": _occupancy_percent(total_minutes, total_rooms, days),
    }
    return rows, totals


def reports_view(request):
    """GET /reports?month=YYYY-MM: per-floor booking count and occupancy."""
    parsed = _parse_month_range(request.GET.get("month"))
    if parsed is None:
        return _html_error("月份格式应为 YYYY-MM", 422)
    month_label, month_start, month_end = parsed
    with connection.cursor() as cursor:
        rows, totals = _build_report_rows(cursor, month_start, month_end)
    context = {
        "month": month_label,
        "rows": rows,
        "totals": totals,
    }
    return render(request, "booking/reports.html", context)


def availability_api(request):
    """GET /api/rooms/availability: tiny JSON helper for the booking page.

    The response is ``{"room_id": int, "available": bool, "start_at": iso,
    "end_at": iso}``.  Malformed input returns 422 as JSON; the check uses the
    same half-open active-only overlap rule as the create endpoint.
    """
    room_id = _parse_positive_int(request.GET.get("room_id"))
    start_at = _parse_local_datetime(request.GET.get("start"))
    end_at = _parse_local_datetime(request.GET.get("end"))
    if room_id is None or start_at is None or end_at is None:
        return JsonResponse({"error": "room_id、start 与 end 均为必填项"}, status=422)
    if end_at <= start_at:
        return JsonResponse({"error": "结束时间必须晚于开始时间"}, status=422)
    with connection.cursor() as cursor:
        conflict_id = _overlap_booking_id(cursor, room_id, start_at, end_at)
    return JsonResponse(
        {
            "room_id": room_id,
            "available": conflict_id is None,
            "conflict_booking_id": conflict_id,
            "start_at": _format_local_iso(start_at),
            "end_at": _format_local_iso(end_at),
        }
    )

"""Deterministic synthetic seed for roombook (SEED=20261224).

The script creates 2 floors, 18 meeting rooms, 40 employees and 300 bookings.
Exactly 25 bookings belong to the legacy_done group.  When the database is at
migration 0001 (before ``0002_status_enum``) those rows are written with the
raw legacy value ``legacy_done`` so the forward data migration can be observed;
when 0002 is already applied they are written as the enum value ``done`` so the
seeded state matches the refactored model.

Every name, e-mail address, room and booking is synthetic.  No real personal
data, customer data or production credential is used anywhere.
"""
import json
import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "roombook.settings")

import django  # noqa: E402

django.setup()

from django.db import connection, transaction  # noqa: E402

from booking.models import Booking, Employee, Floor, Room  # noqa: E402

SEED = 20261224
LOCAL_ZONE = ZoneInfo("Asia/Shanghai")

FLOORS = [
    ("F1", "一层"),
    ("F2", "二层"),
]

ROOM_NAMES = [
    "青松厅", "翠竹厅", "海棠厅", "银杏厅", "紫藤厅", "玉兰厅",
    "木棉厅", "杜鹃厅", "山茶厅", "梧桐厅", "枫叶厅", "丁香厅",
    "茉莉厅", "荷花厅", "桂花厅", "梅花厅", "兰花厅", "菊花厅",
]

EQUIPMENT = [
    "投影仪、白板",
    "投影仪、视频会议",
    "白板、视频会议",
    "投影仪、白板、电话会议",
]

DEPARTMENTS = ["研发一组", "研发二组", "产品部", "设计部", "运营部"]

DURATIONS = [30, 60, 90, 120]


def migration_0002_applied():
    """Return True when booking.0002_status_enum is recorded as applied."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.django_migrations')")
        if cursor.fetchone()[0] is None:
            return False
        cursor.execute(
            "SELECT 1 FROM django_migrations WHERE app = 'booking' AND name = '0002_status_enum'"
        )
        return cursor.fetchone() is not None


def _overlaps(existing, start, end):
    for item_start, item_end in existing:
        if start < item_end and end > item_start:
            return True
    return False


def _pick_slot(rng, occupied, attempts=500):
    """Pick a free 30/60/90/120-minute slot inside 08:00-20:00 on a December day."""
    for _ in range(attempts):
        day = rng.randint(1, 31)
        start_minute = rng.randrange(8 * 60, 19 * 60 + 1, 30)
        duration = rng.choice(DURATIONS)
        end_minute = start_minute + duration
        if end_minute > 20 * 60:
            continue
        start = datetime(2026, 12, day, tzinfo=LOCAL_ZONE) + timedelta(minutes=start_minute)
        end = start + timedelta(minutes=duration)
        if not _overlaps(occupied, start, end):
            return start, end
    raise RuntimeError("unable to find a free slot after %d attempts" % attempts)


def seed():
    rng = random.Random(SEED)
    applied = migration_0002_applied()

    with transaction.atomic():
        Booking.objects.all().delete()
        Room.objects.all().delete()
        Employee.objects.all().delete()
        Floor.objects.all().delete()

        floors = [Floor.objects.create(code=code, name=name) for code, name in FLOORS]

        rooms = []
        for index, name in enumerate(ROOM_NAMES):
            floor = floors[0] if index < 9 else floors[1]
            local_index = (index % 9) + 1
            code = "R%d%02d" % (floor.id, local_index)
            room = Room.objects.create(
                code=code,
                name=name,
                floor=floor,
                capacity=4 + (index % 6) * 2,
                equipment=EQUIPMENT[index % len(EQUIPMENT)],
            )
            rooms.append(room)

        employees = [
            Employee.objects.create(
                employee_no="E%03d" % number,
                name="员工%02d" % number,
                department=DEPARTMENTS[(number - 1) % len(DEPARTMENTS)],
                email="employee%02d@example.invalid" % number,
            )
            for number in range(1, 41)
        ]

        occupied = {room.id: [] for room in rooms}
        rows = []
        for number in range(1, 301):
            room = rooms[rng.randrange(len(rooms))]
            employee = employees[rng.randrange(len(employees))]
            start, end = _pick_slot(rng, occupied[room.id])
            occupied[room.id].append((start, end))
            if number <= 25:
                canonical_status = "legacy_done"
                stored_status = "done" if applied else "legacy_done"
            elif number <= 85:
                canonical_status = "canceled"
                stored_status = "canceled"
            else:
                canonical_status = "active"
                stored_status = "active"
            rows.append(
                Booking(
                    title="预约-%03d" % number,
                    room=room,
                    employee=employee,
                    start_at=start,
                    end_at=end,
                    status=stored_status,
                )
            )
        Booking.objects.bulk_create(rows)

    summary = {
        "seed": SEED,
        "migration_0002_applied": applied,
        "floors": Floor.objects.count(),
        "rooms": Room.objects.count(),
        "employees": Employee.objects.count(),
        "bookings_total": Booking.objects.count(),
        "status_counts": {
            status: Booking.objects.filter(status=status).count()
            for status in ("active", "done", "legacy_done", "canceled")
        },
        "legacy_done_group_total": 25,
        "local_zone": "Asia/Shanghai",
    }
    return summary


if __name__ == "__main__":
    report = seed()
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))

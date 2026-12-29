"""Initial schema: floors, rooms, employees and string-status bookings."""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Floor",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=8, unique=True)),
                ("name", models.CharField(max_length=40, unique=True)),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.CreateModel(
            name="Employee",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("employee_no", models.CharField(max_length=12, unique=True)),
                ("name", models.CharField(max_length=40)),
                ("department", models.CharField(max_length=40)),
                ("email", models.EmailField(max_length=120)),
            ],
            options={"ordering": ["employee_no"]},
        ),
        migrations.CreateModel(
            name="Room",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=16, unique=True)),
                ("name", models.CharField(max_length=40)),
                ("capacity", models.PositiveSmallIntegerField()),
                ("equipment", models.CharField(max_length=120)),
                ("floor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="rooms", to="booking.floor")),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="Booking",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=120)),
                ("start_at", models.DateTimeField()),
                ("end_at", models.DateTimeField()),
                ("status", models.CharField(default="active", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bookings", to="booking.employee")),
                ("room", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bookings", to="booking.room")),
            ],
            options={"ordering": ["start_at", "id"]},
        ),
        migrations.AddIndex(
            model_name="booking",
            index=models.Index(fields=["room", "start_at"], name="booking_room_start_idx"),
        ),
        migrations.AddIndex(
            model_name="booking",
            index=models.Index(fields=["status"], name="booking_status_idx"),
        ),
        migrations.AddIndex(
            model_name="booking",
            index=models.Index(fields=["start_at"], name="booking_start_idx"),
        ),
    ]

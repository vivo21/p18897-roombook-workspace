"""URL map for the roombook app."""
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("rooms", views.rooms_view, name="rooms"),
    path("bookings", views.bookings_view, name="bookings"),
    path("bookings/create", views.booking_create_view, name="booking-create"),
    path("bookings/<int:booking_id>", views.booking_detail_view, name="booking-detail"),
    path("bookings/<int:booking_id>/cancel", views.booking_cancel_view, name="booking-cancel"),
    path("reports", views.reports_view, name="reports"),
    path("api/rooms/availability", views.availability_api, name="room-availability"),
]

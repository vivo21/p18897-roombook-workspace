"""Root URL configuration for roombook."""
from django.urls import include, path

urlpatterns = [
    path("", include("booking.urls")),
]

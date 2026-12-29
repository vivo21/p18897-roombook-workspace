"""Django settings for the roombook meeting-room booking system.

All values are development defaults for local offline runs.  Connection
parameters can be overridden with ROOMBOOK_DB_* environment variables.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("ROOMBOOK_SECRET_KEY", "roombook-local-dev-key-not-for-production")
DEBUG = os.environ.get("ROOMBOOK_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "booking",
]

MIDDLEWARE = [
    "booking.middleware.CurrentEmployeeMiddleware",
]

ROOT_URLCONF = "roombook.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    },
]

WSGI_APPLICATION = "roombook.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("ROOMBOOK_DB_NAME", "roombook"),
        "USER": os.environ.get("ROOMBOOK_DB_USER", "postgres"),
        "PASSWORD": os.environ.get("ROOMBOOK_DB_PASSWORD", "clawhunt123"),
        "HOST": os.environ.get("ROOMBOOK_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("ROOMBOOK_DB_PORT", "5433"),
        "CONN_MAX_AGE": 0,
    }
}

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

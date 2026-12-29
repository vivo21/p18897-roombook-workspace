"""Pytest bootstrap for the roombook verifier.

The verifier is an external observer: it drives the application through HTTP
(Django test client), inspects the source files statically and talks to
PostgreSQL directly with psycopg.  It never imports booking.views or the
reference business functions, so two differently structured correct solutions
are graded by the same checks.

run.sh prepares the database named by ROOMBOOK_DB_NAME before pytest starts;
the pytest-django plugin is explicitly disabled (``-p no:django``) because the
verifier manages its own migration fixtures on dedicated databases.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "roombook.settings")
os.environ.setdefault("ROOMBOOK_DB_NAME", os.environ.get("ROOMBOOK_VERIFY_DB", "roombook_verify"))

import django  # noqa: E402

django.setup()

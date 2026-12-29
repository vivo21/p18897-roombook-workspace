#!/usr/bin/env bash
# One-command verifier runner.
#
#   PYTHON=/path/to/venv/python bash verifier/run.sh
#
# It recreates the verification database, migrates it, seeds the deterministic
# 300-booking fixture and runs the 5 test files (33 cases).  The database
# connection defaults to the local PostgreSQL 17.6 on port 5433 and can be
# overridden with ROOMBOOK_DB_HOST / ROOMBOOK_DB_PORT / ROOMBOOK_DB_USER /
# ROOMBOOK_DB_PASSWORD.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
PY="${PYTHON:-python}"
DB="${ROOMBOOK_VERIFY_DB:-roombook_verify}"
export ROOMBOOK_DB_NAME="$DB"
export ROOMBOOK_VERIFY_DB="$DB"

"$PY" verifier/prepare_db.py "$DB" || exit 1
"$PY" manage.py migrate --noinput || exit 1
"$PY" scripts/seed.py || exit 1
exec "$PY" -m pytest -p no:django -p no:cacheprovider -v -s verifier "$@"

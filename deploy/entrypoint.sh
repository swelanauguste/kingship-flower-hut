#!/bin/sh
set -eu
umask 022
if [ "${1:-}" = "gunicorn" ]; then
    first_run=false
    if [ ! -s "${SQLITE_PATH:-/data/db.sqlite3}" ]; then
        first_run=true
    fi
    python manage.py migrate --noinput
    if [ "$first_run" = true ]; then
        python manage.py seed_products
    fi
    python manage.py collectstatic --noinput
fi
exec "$@"

#!/bin/sh
set -eu
umask 077
export DJANGO_SETTINGS_MODULE=archive.settings
python -m django migrate --noinput
exec gunicorn --bind "0.0.0.0:${APP_PORT:-5001}" --workers 2 --timeout 20 \
    --no-control-socket \
    --limit-request-line 2048 --limit-request-fields 40 \
    archive.wsgi:application

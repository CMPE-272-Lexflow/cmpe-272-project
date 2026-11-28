#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
export DJANGO_SETTINGS_MODULE=config.settings.render_demo
: "${PORT:?Render must supply PORT before starting the application}"

# Render Free has no pre-deploy command. Review migrations before deploying;
# they run against the shared hosted database before this worker starts.
uv run --no-sync python manage.py migrate --noinput
exec uv run --no-sync gunicorn config.wsgi:application \
    --config python:config.gunicorn \
    --bind "0.0.0.0:$PORT" \
    --workers 1

#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
export DJANGO_SETTINGS_MODULE=config.settings.render_demo

# Install only locked runtime dependencies. --no-sync below avoids adding the
# default development dependency group back during management commands.
uv sync --locked --no-dev
uv run --no-sync python manage.py collectstatic --noinput
uv run --no-sync python manage.py check --deploy --fail-level WARNING

#!/bin/bash

# Shehena — dev server against the REMOTE database configured in .env
# (currently Neon `shehena_test`). Same idea as Thosmamis'
# start_dev_with_prod_db.sh: use it to test against real data.
#
# ⚠️  This DB is shared. Migrations are NOT run unless you pass --migrate.
# Redis still comes from the local Docker container.

set -e
cd "$(dirname "${BASH_SOURCE[0]}")"
API_PORT=8010

[ -d ".venv" ] && source .venv/bin/activate || { [ -d venv ] && source venv/bin/activate; }
[ -f ".env" ] || { echo "❌ .env not found"; exit 1; }

docker info >/dev/null 2>&1 && docker compose up -d redis >/dev/null && export REDIS_URL=redis://localhost:6390/0

# Map localhost / <sub>.localhost onto the remote DB's real domains
# (apps/tenants/dev_middleware.py). Dev-only, read-only.
export DEV_LOCALHOST_TENANT_ALIAS=True
export DJANGO_SETTINGS_MODULE=freightbase.settings.development

DB_HOST_SHOWN=$(grep -E '^DB_HOST=' .env | cut -d= -f2)
DB_NAME_SHOWN=$(grep -E '^DB_NAME=' .env | cut -d= -f2)
echo "=============================================="
echo "  Shehena Backend — Dev Server + REMOTE DB"
echo "  Database: $DB_HOST_SHOWN / $DB_NAME_SHOWN"
echo "  Hosts:    localhost -> public, <sub>.localhost -> <sub>.<remote domain>"
echo "=============================================="

if [ "$1" = "--migrate" ]; then
    read -r -p "Run migrations against $DB_NAME_SHOWN on $DB_HOST_SHOWN? [y/N] " ok
    if [ "$ok" = "y" ]; then
        python manage.py migrate_schemas --shared --noinput
        python manage.py migrate_schemas --tenant --noinput
    fi
fi

lsof -ti:$API_PORT >/dev/null 2>&1 && lsof -ti:$API_PORT | xargs kill -9 2>/dev/null && sleep 1
echo "  http://localhost:$API_PORT/  — Ctrl+C to stop"
python manage.py runserver 0.0.0.0:$API_PORT

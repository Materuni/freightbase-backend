#!/bin/bash

# 🚀 Shehena (freightbase) — Local Development Startup
#
# Same shape as Thosmamis' start_dev.sh, adapted to this repo:
#   • Postgres + Redis run in Docker (docker compose up -d db redis)
#   • Django, Celery worker and Celery beat run natively from .venv
#     so you get autoreload and a normal debugger.
#   • The API listens on :8010 — the port the frontend's .env.local
#     (NEXT_PUBLIC_API_PORT=8010) and the Docker setup both expect.
#
# Your .env is left untouched. The DB/Redis values below are exported
# into this shell only, and python-decouple reads real env vars before
# .env, so they win. To work against the remote (Neon) DB in .env
# instead, use ./start_dev_with_remote_db.sh.
#
# Usage:  ./start_dev.sh              # everything
#         ./start_dev.sh --no-celery  # Django only

set -e
cd "$(dirname "${BASH_SOURCE[0]}")"

API_PORT=8010
RUN_CELERY=true
[ "$1" = "--no-celery" ] && RUN_CELERY=false

echo "🚀 Starting Shehena Development Server..."
echo "=============================================="

CELERY_PID=""
BEAT_PID=""
cleanup() {
    echo ""
    echo "🛑 Shutting down..."
    for pid in "$BEAT_PID" "$CELERY_PID"; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
        fi
    done
    echo "   (Postgres/Redis containers left running — stop with: docker compose stop db redis)"
}
trap cleanup EXIT

# ── Virtual environment ──────────────────────────────────────────────
if [ -d ".venv" ]; then VENV_DIR=".venv"
elif [ -d "venv" ]; then VENV_DIR="venv"
else
    echo "❌ Virtual environment not found. Set it up first:"
    echo "   python3.11 -m venv .venv && source .venv/bin/activate"
    echo "   pip install -r requirements/development.txt"
    exit 1
fi
echo "📦 Activating virtual environment ($VENV_DIR)..."
source "$VENV_DIR/bin/activate"

if [ ! -f ".env" ]; then
    echo "⚠️  .env not found — creating from .env.example"
    cp .env.example .env
fi

# ── Postgres + Redis in Docker ───────────────────────────────────────
if ! docker info >/dev/null 2>&1; then
    echo "❌ Docker is not running. Start Docker Desktop and re-run."
    exit 1
fi
echo "🐳 Starting Postgres + Redis containers..."
docker compose up -d db redis

echo -n "⏳ Waiting for Postgres to be healthy"
for i in $(seq 1 60); do
    status=$(docker inspect -f '{{.State.Health.Status}}' freightbase-db 2>/dev/null || echo "")
    [ "$status" = "healthy" ] && break
    echo -n "."; sleep 1
done
echo ""
if [ "$status" != "healthy" ]; then
    echo "❌ Postgres did not become healthy. Check: docker compose logs db"
    exit 1
fi

# Point Django at the containers (host-side ports from docker-compose.yml)
export DJANGO_SETTINGS_MODULE=freightbase.settings.development
export DB_HOST=localhost DB_PORT=5440
export DB_NAME=freightbase DB_USER=postgres DB_PASSWORD=postgres
export REDIS_URL=redis://localhost:6390/0
echo "   Database: $DB_HOST:$DB_PORT/$DB_NAME (Docker)"

# ── Free the API port ────────────────────────────────────────────────
if docker ps --format '{{.Names}}' | grep -q '^freightbase-web$'; then
    echo "🔁 Stopping the Dockerised API (freightbase-web) so :$API_PORT is free..."
    docker compose stop web celery celery-beat >/dev/null
fi
if lsof -ti:$API_PORT >/dev/null 2>&1; then
    echo "🔪 Killing existing process on port $API_PORT..."
    lsof -ti:$API_PORT | xargs kill -9 2>/dev/null; sleep 1
fi

# ── Migrations ───────────────────────────────────────────────────────
# Same sequence as entrypoint.sh. This is django-tenants, so plain
# `migrate` is wrong here, and we deliberately do NOT run makemigrations
# (Thosmamis does) — generating migrations should be a conscious step.
echo "🗄️  Running migrations (shared + tenant schemas)..."
python manage.py repair_migration_state
python manage.py migrate_schemas --shared --noinput
python manage.py quarantine_phantom_tenants
python manage.py migrate_schemas --tenant --noinput
python manage.py init_public_tenant
python manage.py seed_plans

# ── Celery ───────────────────────────────────────────────────────────
mkdir -p logs
if [ "$RUN_CELERY" = true ]; then
    echo "🔄 Starting Celery worker..."
    celery -A freightbase worker -l info --concurrency=2 > logs/celery-worker.log 2>&1 &
    CELERY_PID=$!
    echo "⏰ Starting Celery beat (scheduler)..."
    celery -A freightbase beat -l info --schedule logs/celerybeat-schedule > logs/celery-beat.log 2>&1 &
    BEAT_PID=$!
    sleep 2
    kill -0 "$CELERY_PID" 2>/dev/null || { echo "❌ Celery worker failed — see logs/celery-worker.log"; exit 1; }
    kill -0 "$BEAT_PID"   2>/dev/null || { echo "❌ Celery beat failed — see logs/celery-beat.log"; exit 1; }
    echo "   Worker pid $CELERY_PID, beat pid $BEAT_PID (logs in logs/)"
fi

# ── Django ───────────────────────────────────────────────────────────
echo ""
echo "🌐 Backend API:  http://localhost:$API_PORT/"
echo "   Health:       http://localhost:$API_PORT/health/"
echo "   API docs:     http://localhost:$API_PORT/api/docs/"
echo "   Admin:        http://localhost:$API_PORT/admin/"
echo ""
echo "🔗 Frontend: cd ../../Frontend/freightbase-frontend && npm run dev"
echo "   then open http://localhost:3000 (tenants live at http://<sub>.localhost:3000)"
echo ""
echo "Press Ctrl+C to stop"
echo "=============================================="
python manage.py runserver 0.0.0.0:$API_PORT

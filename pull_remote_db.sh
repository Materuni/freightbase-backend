#!/bin/bash

# 📥 Copy the REMOTE database (from .env, e.g. Neon shehena_test) into the
#    LOCAL Docker Postgres used by start_dev.sh.
#
#  • Read-only on the remote side: it only runs pg_dump there.
#  • REPLACES the local `freightbase` database (asks first).
#  • Rewrites the copied workspace domains to <sub>.localhost so existing
#    clients open at http://<sub>.localhost:3000 like locally-made ones.
#  • Keeps the dump in dumps/ so you can restore again without re-downloading:
#        ./pull_remote_db.sh --from dumps/remote_YYYYmmdd_HHMM.dump
#
#  After it finishes:  ./start_dev.sh
#  (that applies any migrations your branch has that the remote doesn't)

set -e
cd "$(dirname "${BASH_SOURCE[0]}")"

LOCAL_CONTAINER=freightbase-db
LOCAL_DB=freightbase
LOCAL_USER=postgres

envval() { grep -E "^$1=" .env | head -1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//'; }

docker info >/dev/null 2>&1 || { echo "❌ Docker is not running. Start Docker Desktop."; exit 1; }
[ -f .env ] || { echo "❌ .env not found"; exit 1; }

R_HOST=$(envval DB_HOST); R_PORT=$(envval DB_PORT); R_PORT=${R_PORT:-5432}
R_NAME=$(envval DB_NAME); R_USER=$(envval DB_USER); R_PASS=$(envval DB_PASSWORD)
case "$R_HOST" in
  ""|localhost|127.0.0.1|db) echo "❌ .env DB_HOST is '$R_HOST' — that's not a remote database."; exit 1;;
esac
CONN="host=$R_HOST port=$R_PORT dbname=$R_NAME user=$R_USER sslmode=require"

echo "=============================================="
echo "  Remote: $R_HOST / $R_NAME"
echo "  Local:  $LOCAL_CONTAINER / $LOCAL_DB  (will be REPLACED)"
echo "=============================================="

echo "🐳 Starting local Postgres..."
docker compose up -d db >/dev/null
for i in $(seq 1 60); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' $LOCAL_CONTAINER 2>/dev/null)" = "healthy" ] && break; sleep 1
done
LOCAL_MAJOR=$(docker exec $LOCAL_CONTAINER psql -U $LOCAL_USER -tAc "show server_version_num" | cut -c1-2)

mkdir -p dumps
if [ "$1" = "--from" ] && [ -n "$2" ]; then
    DUMP="$2"
    [ -f "$DUMP" ] || { echo "❌ $DUMP not found"; exit 1; }
    PG_MAJOR=${PG_MAJOR:-$LOCAL_MAJOR}   # client tools match the local server
    echo "📦 Using existing dump: $DUMP"
else
    echo "🔎 Checking remote Postgres version..."
    REMOTE_NUM=$(docker run --rm -e PGPASSWORD="$R_PASS" postgres:17-alpine \
        psql "$CONN" -tAc "show server_version_num") \
        || { echo "❌ Could not connect to the remote DB. Check .env credentials / network."; exit 1; }
    PG_MAJOR=$(echo "$REMOTE_NUM" | tr -d ' ' | cut -c1-2)
    echo "   Remote is Postgres $PG_MAJOR, local is Postgres $LOCAL_MAJOR"

    DUMP="dumps/remote_$(date +%Y%m%d_%H%M).dump"
    echo "📥 Dumping remote database (all schemas, every workspace)... this can take a few minutes"
    docker run --rm -e PGPASSWORD="$R_PASS" -v "$PWD/dumps:/dumps" postgres:${PG_MAJOR}-alpine \
        pg_dump "$CONN" -Fc --no-owner --no-privileges -f "/dumps/$(basename "$DUMP")"
    echo "   Saved $DUMP ($(du -h "$DUMP" | cut -f1))"
fi

if [ "$PG_MAJOR" -gt "$LOCAL_MAJOR" ] 2>/dev/null; then
    echo "⚠️  Remote is newer (PG $PG_MAJOR) than local (PG $LOCAL_MAJOR). Restoring anyway;"
    echo "   a few harmless 'unrecognized parameter' warnings are expected."
fi

read -r -p "Replace local database '$LOCAL_DB' with this copy? [y/N] " ok
[ "$ok" = "y" ] || { echo "Cancelled. Dump kept at $DUMP"; exit 0; }

# Stop anything holding connections to the local DB
if docker ps --format '{{.Names}}' | grep -q '^freightbase-web$'; then docker compose stop web celery celery-beat >/dev/null; fi
if lsof -ti:8010 >/dev/null 2>&1; then echo "🔪 Stopping the dev server on :8010"; lsof -ti:8010 | xargs kill -9 2>/dev/null || true; fi

echo "🗑️  Recreating local database..."
docker exec $LOCAL_CONTAINER psql -U $LOCAL_USER -d postgres -q \
    -c "DROP DATABASE IF EXISTS $LOCAL_DB WITH (FORCE);" -c "CREATE DATABASE $LOCAL_DB;"

echo "📤 Restoring..."
# Client tools must be >= the dump's version, so run pg_restore from an
# image matching the dump, inside the db container's network namespace.
set +e
docker run --rm -i --network container:$LOCAL_CONTAINER -e PGPASSWORD=postgres \
    -v "$PWD/dumps:/dumps" postgres:${PG_MAJOR}-alpine \
    pg_restore -h localhost -U $LOCAL_USER -d $LOCAL_DB --no-owner --no-privileges \
    "/dumps/$(basename "$DUMP")" 2> dumps/last_restore.log
RC=$?
set -e
if [ $RC -ne 0 ]; then
    echo "   pg_restore reported $(grep -c 'error:' dumps/last_restore.log) error(s) — see dumps/last_restore.log"
    echo "   (version-parameter warnings are harmless; anything about tables is not)"
fi

echo "🌐 Pointing copied workspaces at <sub>.localhost..."
docker exec -i $LOCAL_CONTAINER psql -U $LOCAL_USER -d $LOCAL_DB -v ON_ERROR_STOP=1 -q <<'SQL'
BEGIN;
-- public tenant: just 'localhost' (init_public_tenant also ensures it)
DELETE FROM tenants_domain d USING tenants_tenant t
  WHERE d.tenant_id = t.id AND t.schema_name = 'public';
INSERT INTO tenants_domain (domain, tenant_id, is_primary)
  SELECT 'localhost', id, true FROM tenants_tenant WHERE schema_name = 'public';
-- workspaces: keep one primary domain each, renamed to <first-label>.localhost
DELETE FROM tenants_domain d USING tenants_tenant t
  WHERE d.tenant_id = t.id AND t.schema_name <> 'public' AND NOT d.is_primary;
UPDATE tenants_domain d SET domain = split_part(d.domain, '.', 1) || '.localhost'
  FROM tenants_tenant t
  WHERE d.tenant_id = t.id AND t.schema_name <> 'public' AND d.domain NOT LIKE '%.localhost';
COMMIT;
SELECT d.domain AS workspace_host, t.schema_name, t.schema_status
  FROM tenants_domain d JOIN tenants_tenant t ON t.id = d.tenant_id ORDER BY 1;
SQL

echo ""
echo "✅ Done. Next: ./start_dev.sh   (applies your branch's pending migrations)"
echo "   Then log in at http://localhost:3000 with an existing test account."

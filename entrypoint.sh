#!/bin/sh
set -e
echo "Waiting for PostgreSQL at ${DB_HOST}:${DB_PORT}..."
until python -c "import socket,os; s=socket.socket(); s.settimeout(2); s.connect((os.environ.get('DB_HOST','db'), int(os.environ.get('DB_PORT','5432')))); s.close()" 2>/dev/null; do sleep 1; done
echo "PostgreSQL reachable."
if [ "$RUN_MIGRATIONS" = "true" ]; then
  # Executor-based repair first: the module rebuild rewrote migration
  # dependencies, so already-migrated databases fail migrate's
  # check_consistent_history() gate forever (2026-08-24 outage). This
  # applies whatever is genuinely pending in dependency order, after which
  # the checks below pass. No-op on healthy databases.
  echo "repair_migration_state"; python manage.py repair_migration_state
  echo "migrate_schemas --shared"; python manage.py migrate_schemas --shared --noinput
  # Interrupted/retried signups leave Tenant rows with no Postgres schema.
  # migrate_schemas --tenant would SET search_path to those names and die
  # with "no schema has been selected to create in" — one ghost kills the
  # deploy. Same kezmak-real-estate 2026-08-05 pattern: quarantine first,
  # then migrate (SkipMissingSchemaExecutor also skips any still-in-flight).
  echo "quarantine_phantom_tenants"; python manage.py quarantine_phantom_tenants
  echo "migrate_schemas --tenant"; python manage.py migrate_schemas --tenant --noinput
  echo "init_public_tenant"; python manage.py init_public_tenant
  echo "seed_plans"; python manage.py seed_plans
  echo "collectstatic"; python manage.py collectstatic --noinput
fi
exec "$@"

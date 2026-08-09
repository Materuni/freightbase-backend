# Cross-Cutting: Observability & Ops

**Status:** 🔴 Not started
**Owner:** _unassigned_

## Current state

Infra is genuinely further along than the code-level gaps suggest: docker-compose (db/redis/web/frontend), Dockerfiles, an Ansible deploy playbook, and GitHub Actions CI/CD on both repos, with a live production domain already wired (subdomains under `kezmak.co.tz`, Traefik-fronted). What's missing is the layer that tells you when something breaks in production: no Sentry (or equivalent) reference found in settings or requirements, and no structured logging/metrics setup confirmed.

## Gap list

| Area | Current state | Needed |
|---|---|---|
| Error tracking | None | Sentry (or equivalent) wired into Django settings, capturing exceptions with tenant context attached (schema name, tenant id) so errors can be triaged per-customer |
| Structured logging | Default Django logging (unclear if configured) | JSON-structured logs including tenant/schema name on every request, shippable to a log aggregator |
| Health checks | Basic `health/` endpoint exists on the public urlconf | Extend to check DB and Redis connectivity, not just return `{"status": "ok"}` unconditionally |
| Uptime/alerting | None confirmed | Alerting on health-check failures, high error rate, or Celery queue backlog |
| Celery monitoring | Celery + Redis configured (`CELERY_TASK_ALWAYS_EAGER` for dev) | Flower or equivalent for production queue visibility; alert on failed/stuck tasks (especially billing lifecycle tasks once built) |
| Backups | Unknown — Thosmamis has a `Database Backups` folder suggesting manual practice today | Automated Postgres backup schedule per environment, with a documented restore procedure (multi-tenant means one restore affects every tenant — test this explicitly) |
| Secrets management | `.env` files, `python-decouple` | Fine for current stage; revisit before scaling the team beyond two developers |

## Implementation checklist

- [ ] Add Sentry SDK (or chosen alternative), configure `SENTRY_DSN` via env, tag events with `tenant.schema_name` from `connection.schema_name`
- [ ] Configure structured logging (e.g. `python-json-logger` or Django's logging config) with tenant context in every log line
- [ ] Extend `health/` to actually ping the database and Redis, return 503 on failure (needed for load balancer / uptime checks to mean something)
- [ ] Stand up an uptime monitor (even a simple external ping service) against the health endpoint and the marketing/apex site
- [ ] Add Celery task monitoring (Flower or equivalent) and alert on task failures — this becomes critical once billing lifecycle automation (see `02-payments-billing.md`) depends on scheduled tasks actually running
- [ ] Document and test a full backup/restore procedure against a staging environment — specifically confirm a restore doesn't require re-running `provision_tenant` for every existing tenant
- [ ] Add a basic runbook doc (`docs/runbooks/`) for the two most likely incidents: a single tenant's schema corrupted/needs restore, and the public schema (auth/billing) has an issue affecting all tenants

## Acceptance criteria
- [ ] An unhandled exception in production shows up in Sentry within seconds, tagged with which tenant hit it
- [ ] A simulated DB outage causes the health endpoint to return non-200 and triggers an alert
- [ ] A test restore of a single tenant's schema from backup succeeds without touching other tenants' data

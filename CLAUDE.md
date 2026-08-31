# CLAUDE.md — Freightbase Backend

Freightbase is Muniko's own SaaS venture (working company name: Materuni, not yet
incorporated), built with a team that's still forming. It is being rebuilt
module-by-module to reach functional parity with Thosmamis (Thosma's system) — it is
**not** owned by Kezmak or Thosma. See the shared system's `MASTER_PROFILE.md` §
Business Structure if that's ever unclear.

## Source of truth for this repo's build state

`docs/gap-closure/` is authoritative for what's implemented and what's not:

- `docs/gap-closure/README.md` — master tracker, per-module status
- `docs/gap-closure/RULES.md` — the program's rulebook (re-verification, phase gates,
  testing bar, commit policy) — read this in full before implementation work
- `docs/gap-closure/modules/` — six-file kits per module, or a flat file if not yet
  scaffolded

Before any implementation work, follow the `gap-closure-module-workflow` skill/process:
re-verify a module's documented status against actual code before trusting it — that's
exactly what caught the Module 8 cash-payment gap (tracker said near-complete, the
payment path never actually validated funds). Full workflow text also backed up at
`~/Development/codenamuniko-ai-system/cowork-skills/gap-closure-module-workflow.md` if
the Cowork-native skill isn't available in this session.

## Shared cross-project context

This repo also has a shared knowledge system at `~/Development/codenamuniko-ai-system`
(Muniko's cross-project profile, engineering principles, communication rules, and
durable project decisions). Before significant architectural work, also read:

- `~/Development/codenamuniko-ai-system/MASTER_PROFILE.md`
- `~/Development/codenamuniko-ai-system/ENGINEERING_PRINCIPLES.md`
- `~/Development/codenamuniko-ai-system/COMMUNICATION.md`
- `~/Development/codenamuniko-ai-system/projects/freightbase/` — this project's own
  durable context, decisions (`DECISIONS.md`), and current state (`CURRENT_STATE.md`)

That repo doesn't override anything here — `docs/gap-closure/` remains this repo's own
authority for implementation state. The shared system holds identity/business context
and cross-project engineering principles.

## API docs (Swagger is the contract)

There is no maintained Postman collection. The live contract is the OpenAPI schema
and Swagger UI (`/api/schema/`, `/api/docs/`, via drf-spectacular), generated from
`freightbase.urls_docs` so both public-apex and tenant routes appear.

- Production: `https://api.shehena.co.tz/api/docs/`
- Local: `http://localhost:8010/api/docs/`
- Standing frontend guide: `FRONTEND_API.md`

When you add or change an endpoint or serializer field, update `@extend_schema`
(and any `OpenApiParameter`) in the **same change**. A stale schema is worse than
no schema. `@extend_schema` must be the **outermost** decorator when stacked with
`@action` — inner annotations are silently dropped. Query parameters must be
`OpenApiParameter(...)` instances, never plain dicts.

New `include(...)` under `/api/` in `freightbase/urls.py` or `urls_public.py`
must also be added to `SCHEMA_API_MODULES` and the urlpatterns in
`freightbase/urls_docs.py`.

## Don't put secrets here

No API keys, credentials, or `.env` contents in commits — this applies to both this
repo and the shared knowledge system.

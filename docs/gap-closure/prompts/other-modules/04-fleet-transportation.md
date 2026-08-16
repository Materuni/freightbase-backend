# Claude Code task: Module 4 — Fleet (Transportation) — scaffold and implement

You're implementing a module of the Freightbase gap-closure program: bringing Freightbase (a multi-tenant SaaS) to feature parity with Thosmamis (the proven single-tenant system it's a copy of, and Kezmak's first real client). This repo is `freightbase-backend`. All governance for this program lives in `docs/gap-closure/RULES.md` — **read it in full before doing anything else.** It's the constitution for this workflow; this prompt is the specific assignment inside it.

## Your assignment

- Module: 4 — Fleet (Transportation)
- Current doc: `docs/gap-closure/modules/04-fleet-transportation.md` — a condensed flat file. It already contains a real gap list, tenant-configuration decisions, an implementation checklist, and acceptance criteria; it is source material, not a stub.
- Worked examples of the target six-file format: `docs/gap-closure/modules/01-accounts-branches/` and `docs/gap-closure/modules/08-cash-management/` — read at least one of these in full before scaffolding, so you match their depth and tone rather than producing a thin copy of the blank templates.

**Known finding from the deep audit:** the trip lifecycle state machine (the largest gap found in this module) lives mostly in view/service logic in Thosmamis, not in the models — re-read the actual views, not just the model fields, during Step 1. Also: trip fuel-checkpoint planning is shared with Module 6 (Fuel Management) in Thosmamis's own code — check whether Module 6 has already built this before duplicating it here. And the driver-fields-on-User-vs-`fleet.Driver` placement decision is currently blocking Module 1 Phase E — resolve it here and record the decision in both modules' `rules.md`.

## Step 0 — Scaffold into the six-file structure (`RULES.md` §2)

1. Read `docs/gap-closure/modules/04-fleet-transportation.md` in full.
2. Create `docs/gap-closure/modules/04-fleet-transportation/` and copy each file from `docs/gap-closure/_templates/` (`prd.md`, `architecture.md`, `design.md`, `phases.md`, `rules.md`, `memory.md`) as a starting skeleton.
3. Fill each file from the flat file's content:
   - `prd.md` — why the module matters, scope in/out, user stories, acceptance criteria, dependencies, success metrics
   - `architecture.md` — system context, data model, and data-flow maps for the module's most important operations (use the `RULES.md` §4 template — Source / Used by / Altered by / Final destination / Tenant isolation check)
   - `design.md` — API surface, state machines, business rules, permission matrix, edge cases, reused patterns
   - `phases.md` — convert the flat file's implementation checklist into explicit phase blocks, each with a Status line, a Depends-on line, its checkboxes, and a verification checklist referencing `RULES.md` §1
   - `rules.md` — module-specific sequencing and tenant-configuration notes; state explicitly that it adds to, never weakens, the program-wide `RULES.md`
   - `memory.md` — seed with one dated entry documenting the scaffold itself: what was read, what was found, what's still open
4. Update `docs/gap-closure/README.md`'s tracker row for this module to link to the new folder (point at `phases.md`, matching how Modules 1 and 8 are linked).
5. Leave `docs/gap-closure/modules/04-fleet-transportation.md` in place — don't delete it. A human will remove it once the six-file kit has been used and confirmed accurate.
6. Check `docs/gap-closure/README.md`'s "Suggested phasing" section and this module's new `rules.md` for cross-module coupling before starting Step 1 — some modules are explicitly meant to be built together with another module's phase, not independently.

## Step 1 — Pre-implementation re-verification (`RULES.md` §1)

Do this even though you just scaffolded the docs yourself — the flat file's content may itself be stale relative to current code:

1. Check `git log` for the relevant app directory since the flat file's stated verification date.
2. Spot-check 2–3 files the doc makes specific claims about instead of trusting them blindly.
3. If this module depends on another module (check the dependency table you just wrote in `prd.md`), open that dependency's `memory.md` and confirm its exit criteria were **actually** met — a tracker cell in `README.md` can be stale.
4. Record what you checked and found in `memory.md` before writing implementation code.
5. If re-verification turns up something wrong, correct it in this same pass — per `RULES.md` §7, live code wins over docs.

## Environment

This is a Django + django-tenants + PostgreSQL project. Bring the database and cache up first:

```
docker compose up -d db redis
```

Then verify the database is actually reachable before doing anything else — don't assume it's up just because the command didn't error:

```
docker compose ps
docker compose run --rm web python manage.py check --database default
```

`docker compose ps` should show `db` as `healthy`, and the `check` command should exit cleanly with no errors — it goes through the exact `DB_HOST`/`DB_PORT` and Docker network the tests will use, which is a more representative check than pinging Postgres directly. If either fails, stop and report the actual error rather than proceeding into migrations against a database that isn't really there.

Run migrations and the app/tests inside the `web` service:

```
docker compose run --rm web python manage.py makemigrations
docker compose run --rm web python manage.py migrate
docker compose run --rm web pytest
```

If `web` needs rebuilding after a dependency change: `docker compose build web`.

## Step 2 — Implement, phase by phase

Work through the phases you just defined in `phases.md`, in order, respecting each phase's Depends-on line. For each phase: models → migrations → serializers → views/permissions → seed data → tests, matching existing codebase conventions (check `apps/core/permissions.py` and nearby tenant apps for the established patterns) rather than inventing new ones.

## Tests and fixing errors — this is the part that actually matters

Run the real test suite after every meaningful change. When something fails: read the actual error, form a real hypothesis, fix the root cause — don't loosen an assertion or delete a test to make it pass. Follow `RULES.md` §5 in full: failure-path unit tests, negative-case permission tests, concurrency tests for anything touching money or a shared balance, cross-tenant isolation tests, and a full suite run before considering any phase done.

## Phase completion gate (`RULES.md` §3) — run this after each phase, not just once at the end

1. Every task checkbox for the phase in `phases.md` is checked, honestly.
2. New tests pass **and** the full existing suite still passes.
3. Every new/changed data path is documented in `architecture.md` per the `RULES.md` §4 template.
4. `prd.md`'s status header reflects reality (compound status, not rounded up).
5. `docs/gap-closure/README.md`'s tracker row is updated to match.
6. A dated `memory.md` entry is added.

## Commit policy — read this carefully

Commit locally with clear, incremental messages, matching the repo's existing style (e.g. `fleet: add <thing>`). **Do not run `git push`. Do not open a pull request. Do not merge to `main`.** Create a dedicated branch first if you're not already on one: `git checkout -b module/04-fleet-transportation/scaffold-and-phase-1`. Leave everything there for a human to review and push.

## When you're done — and what happens next

Summarize: what you built, what you verified against live code (and whether anything in the docs was wrong and got corrected), what tests you added and ran, and anything you're unsure about or that needs a human decision.

**If the phase completion gate above is fully cleared and nothing came up that needs a human call:** don't stop here. Open `docs/gap-closure/prompts/01-accounts-branches/phase-E.md` and start it as your next assignment in this same session, continuing straight through — that's the next phase in the build order and it's ready to start now that this one is done. This is a full auto-chain: keep going through the sequence without waiting for further input.

**If you hit a genuine blocker** — a business rule that needs clarification, a dependency whose exit criteria turn out not to actually be met despite what a doc says, or any decision that isn't yours to make on money-handling logic — stop where you are. Write exactly what's blocked into this module's `memory.md`, and end your response with a clear, specific summary of what a human needs to decide before anything continues. Guessing on a financial business rule is worse than stopping.

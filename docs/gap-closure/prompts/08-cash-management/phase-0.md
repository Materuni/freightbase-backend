# Claude Code task: Module 8 — Cash Management — Phase 0: Branch-backed fund validation (the module's actual core function)

You're implementing one phase of the Freightbase gap-closure program: bringing Freightbase (a multi-tenant SaaS) to feature parity with Thosmamis (the proven single-tenant system it's a copy of, and Kezmak's first real client). This repo is `freightbase-backend`. All governance for this program lives in `docs/gap-closure/RULES.md` — **read it in full before doing anything else if you haven't already this session.** It's the constitution for this workflow; this prompt is just the specific assignment inside it.

## Your assignment

- Module: 8 — Cash Management
- Phase: 0 — Branch-backed fund validation (the module's actual core function)
- Docs: `docs/gap-closure/modules/08-cash-management/phases.md` (this phase's checklist — the actual source of truth for what to build; don't skip reading it in full), plus `architecture.md`, `design.md`, `prd.md`, `rules.md`, `memory.md` in the same folder
- Depends on: Module 1 Phase B (Branch model) and Phase C (BranchTransaction ledger) — hard blocker. Do not start until both have cleared their exit criteria; confirm via `docs/gap-closure/modules/01-accounts-branches/memory.md`, not just the tracker.

## Before writing any code

1. Read `docs/gap-closure/RULES.md` §1 and actually follow it: check `git log` for the relevant app directories since the doc's last-verified date (2026-08-09); spot-check 2–3 files the docs make specific claims about instead of trusting them blindly; and if this phase depends on another phase or module (see "Depends on" above), open that dependency's `memory.md` and confirm its exit criteria were **actually** met — a tracker cell in `README.md` can be stale or optimistic, that's exactly what this step exists to catch.
2. Read `docs/gap-closure/modules/08-cash-management/phases.md` for this phase's exact checklist, `design.md` for the API surface/state machine/business rules, and `architecture.md` for the data-flow maps already documented for related operations — build on them, don't re-derive from scratch.
3. Record what you checked and found in `docs/gap-closure/modules/08-cash-management/memory.md` **before** writing code, per `RULES.md` §1 step 5 — even a short "re-verified, still accurate, no changes needed" entry is useful signal for whoever picks this up next.
4. If re-verification turns up something the docs got wrong, fix the doc in this same pass — per `RULES.md` §7, live code wins over docs, and corrections happen where they're found, not as a follow-up ticket.

**This is the highest-priority phase in the entire gap-closure program.** Freightbase's current `CashRequest.record_payment()` just increments a counter — no branch check, no debit, no verification the money exists. Every office/file/trip expense in the business routes through this model. Read `docs/gap-closure/modules/08-cash-management/prd.md` §1 in full before starting; it explains why this module isn't a peer of the other twelve.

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

Run migrations and the app/tests inside the `web` service so environment variables and the Docker network resolve the way the project expects:

```
docker compose run --rm web python manage.py makemigrations
docker compose run --rm web python manage.py migrate
docker compose run --rm web pytest
```

If `web` needs rebuilding after a dependency change: `docker compose build web`.

## Implementation

Work this phase's checklist in `docs/gap-closure/modules/08-cash-management/phases.md` top to bottom — models → migrations → serializers → views/permissions → seed data → tests. Match the conventions already in the codebase (existing permission classes in `apps/core/permissions.py`, existing tenant-scoped app structure, existing serializer/view patterns in nearby apps) rather than inventing new ones. Check `design.md`'s "Reused patterns" section for anything explicitly flagged as a pattern to follow.

## Tests and fixing errors — this is the part that actually matters

Run the real test suite after every meaningful change, not just once at the end. When something fails:

- Read the actual error/traceback, form a real hypothesis about the cause, and fix the root cause — don't loosen an assertion, skip a test, or delete a test to make the run green.
- If a migration fails against the real database, fix the migration; don't hand-edit the database to route around it.
- Follow `RULES.md` §5 in full: unit tests including failure paths, negative-case tests for every permission check, concurrency tests for anything touching money or a shared balance, cross-tenant isolation tests, and a **full suite run** — not just this phase's new tests — before considering the phase done. This phase is exactly the case that concurrency rule is written for: re-validate the branch balance immediately before debiting, inside the same locked transaction, mirroring Thosmamis's explicit race-condition guard, and write the test that proves two simultaneous payments against the same branch can't both succeed past the balance.

## Phase completion gate (`RULES.md` §3) — all of these, not just "the code compiles"

1. Every task checkbox for this phase in `phases.md` is checked, honestly — only check off what's actually done and actually tested.
2. New tests pass **and** the full existing suite still passes.
3. Every new or changed data path is documented in `architecture.md` using the data-flow-map template from `RULES.md` §4 (Source / Used by / Altered by / Final destination / Tenant isolation check).
4. `docs/gap-closure/modules/08-cash-management/prd.md`'s status header is updated to reflect reality — a compound note ("Phase 0 done, next phase not started") beats rounding up to a clean-sounding status.
5. `docs/gap-closure/README.md`'s master tracker row for this module is updated to match.
6. A dated entry is added to `docs/gap-closure/modules/08-cash-management/memory.md`: what shipped, what was found, what's still open.

## Commit policy — read this carefully

Commit your work locally with clear, incremental messages as you go, matching the repo's existing style (e.g. `cash: add <short description of what this phase builds>`). **Do not run `git push`. Do not open a pull request. Do not merge to `main`.** If you're not already on a dedicated branch, create one first: `git checkout -b module/08-cash-management/phase-0`. Leave everything there for a human to review and push themselves.

## When you're done — and what happens next

Summarize: what you built, what you verified against live code (and whether anything in the docs was wrong and got corrected), what tests you added and ran, and anything you're unsure about or that needs a human decision.

**If the phase completion gate above is fully cleared and nothing came up that needs a human call:** don't stop here. Open `docs/gap-closure/prompts/08-cash-management/phase-A.md` and start it as your next assignment in this same session, continuing straight through — that's the next phase in the build order and it's ready to start now that this one is done. This is a full auto-chain: keep going through the sequence without waiting for further input.

**If you hit a genuine blocker** — a business rule that needs clarification, a dependency whose exit criteria turn out not to actually be met despite what a doc says, or any decision that isn't yours to make on money-handling logic — stop where you are. Write exactly what's blocked into this module's `memory.md`, and end your response with a clear, specific summary of what a human needs to decide before anything continues. Guessing on a financial business rule is worse than stopping.

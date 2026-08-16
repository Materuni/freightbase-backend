# Claude Code task: Structural refactor — split `apps.operations` into `apps.transportation` and `apps.clearance`

This is a cross-cutting structural fix, not a normal module phase. Read `docs/gap-closure/RULES.md` in full first if you haven't this session — the discipline (re-verify, test, document, commit-don't-push) still applies, but this task doesn't map onto one module's `phases.md` checklist, so track it as described below instead.

## Why this exists

`apps.operations` currently holds two unrelated business domains: `Trip`/`TruckAssignment` (Module 4, Fleet/Transportation) and `ClearanceFile`/`ClearanceWorkflow` (Module 3, Operations/Clearance). Thosmamis — the system this program exists to reach parity with — keeps these as two entirely separate apps (`apps.transportation` and `apps.clearance`), and nothing in this codebase or its docs ever explained why Freightbase merged them. The user has decided, correctly, that fixing this now (two modules and ~150 tests in) is cheaper than fixing it later once more code depends on the wrong boundary.

**One thing this refactor should *not* undo:** `apps.fleet` (`Vehicle`, `Driver`) staying separate from trips. Thosmamis has no equivalent split — `Vehicle` lives inside its single `transportation` app and driver fields live on `User` — but Module 4's own Phase A re-verification pass already evaluated this specific Freightbase divergence and confirmed it as a deliberate, correct improvement (see `docs/gap-closure/modules/01-accounts-branches/memory.md`'s Phase D entry and `docs/gap-closure/modules/04-fleet-transportation/memory.md`). Keep `apps.fleet` exactly as it is. Only `Trip`/`TruckAssignment` and `ClearanceFile`/`ClearanceWorkflow` are moving.

## Target structure

- `apps.transportation` (new) — `Trip`, `TruckAssignment`, their serializers/views/admin/urls/tests. This is what's currently `apps/operations/models/trip.py` and `apps/operations/models/assignment.py` plus everything that serves them.
- `apps.clearance` (new) — `ClearanceFile`, `ClearanceWorkflow`, their serializers/views/admin/urls/tests. This is `apps/operations/models/clearance_file.py` and `clearance_workflow.py` plus everything that serves them.
- `apps.operations` — retired entirely once everything is moved. Don't leave an empty shell app registered.
- `apps.fleet` — untouched.

## Step 0 — Safety checks before moving anything

1. **Confirm no real tenant data exists yet.** Check `Tenant.objects.all()` (or the equivalent schema list) against the live database. This refactor assumes a clean pre-launch rewrite (drop and regenerate migrations) is safe because there's no production data to migrate. If any real tenant schema exists, **stop and report back** — that changes this from a rewrite into an actual data migration (`SeparateDatabaseAndState` operations, or a scripted data-preserving move), which needs a different, more careful plan than this prompt describes.
2. **Check `git status` for the in-progress Module 3 work already sitting in `apps/operations`** (`apps/operations/permissions.py`, `apps/operations/tests/test_clearance_authorization.py`, and whatever else is uncommitted). If it's coherent and matches what Module 3's `memory.md`/`phases.md` says should exist, commit it first, as its own commit, in its current location — then this refactor's diff will cleanly show those files moving, rather than mixing "new Module 3 work" and "structural move" into one commit. If it's incomplete or broken, use your judgment and note what you did in your summary.

## Step 1 — Re-verification (RULES.md §1, applied to this cross-cutting task)

Re-read the actual Thosmamis `apps/transportation/` and `apps/clearance/` model files (not just the summaries in this prompt) to confirm the target shape before moving anything — this prompt's description of what belongs where is a starting point, not gospel.

## Step 2 — Do the split

1. Create `apps/transportation/` and `apps/clearance/` with the standard Django app layout (`models/`, `serializers/`, `views/`, `admin.py`, `apps.py`, `urls.py`, `tests/`, migrations).
2. Move `Trip` and `TruckAssignment` (and their serializers/views/admin entries/tests) into `apps.transportation`. Move `ClearanceFile` and `ClearanceWorkflow` (and theirs) into `apps.clearance`. Preserve the actual model/view/serializer logic as-is where it's already correct and tested — this is a relocation, not a rewrite of business logic. Only change what the app boundary itself requires (imports, `app_label`, related_name collisions if any).
3. **Grep the whole repo for every reference to `apps.operations`** — not just inside the app itself. Check at minimum: `apps/cash/models/request.py` (the `trip`/`clearance_file` FKs on `CashRequest`), `apps/core/permissions.py`, `freightbase/settings/base.py` (`TENANT_APPS`), `freightbase/urls.py`, `seed_demo.py`, and any other management command or cross-app import. Update every one.
4. Update `TENANT_APPS` in `freightbase/settings/base.py`: remove `apps.operations`, add `apps.transportation` and `apps.clearance`.
5. Delete `apps/operations/` once nothing references it anymore. Confirm with `python manage.py check` that nothing is still importing from it.
6. Delete the old `apps/operations` migrations and generate fresh initial migrations for `apps.transportation` and `apps.clearance` (safe pre-launch per Step 0's confirmation — don't carry forward migration history that references an app that no longer exists).

## Step 3 — Get everything passing again

This will break a meaningful number of currently-passing tests purely from import paths and app labels changing, separate from any real logic. Run the full suite, and for each failure: confirm it's a mechanical fallout of the move (import path, `app_label`, FK `to=` string referencing `"operations.Trip"` etc.) rather than a real behavior change, and fix the reference. If you find a failure that isn't mechanical — an actual behavior difference introduced by the move — stop and think about it properly rather than patching it to pass; that's a real regression, not refactor noise.

Follow `RULES.md` §5 as usual: the full suite must pass, not just the moved tests.

## Step 4 — Update the docs

This isn't one module's phase, so update both modules' docs to reflect the new, correct structure:

- `docs/gap-closure/modules/04-fleet-transportation/architecture.md` §1 (System context) — replace the `apps.operations` references with `apps.transportation`, and correct the earlier note that said `TruckAssignment` living alongside `Trip` matched Thosmamis's placement "inside `apps.transportation`" — that's now literally true rather than true-of-Thosmamis-only.
- `docs/gap-closure/modules/03-operations-clearance/` — if this module has been scaffolded into the six-file format already (check first), update its `architecture.md` the same way. If it's still the flat file, note the new app name there instead.
- Both modules' `memory.md` — a dated entry explaining what moved, why (this conversation's finding: Freightbase had silently merged two separate Thosmamis apps, with no documented reason, discovered when the user went looking for "transportation" code and found none), and confirming `apps.fleet` was deliberately left untouched and why.
- `docs/gap-closure/README.md` — add a line to "Key cross-module findings from the deep audit" (or a new section if that one's not the right fit) noting the app structure was corrected, so this doesn't get rediscovered as a surprise later.

## Step 5 — Commit

Same standing policy as everywhere else in this program: commit locally with clear messages (the safety-check commit from Step 0.2 separate from the refactor commit(s)), **do not push, do not open a PR, do not merge to `main`**.

## When you're done

Summarize: what moved where, what broke and got fixed (mechanical vs. anything that needed real thought), full suite pass count before/after, and confirm explicitly that `apps.fleet` was left untouched. Note whether Module 3's in-progress work needed any adjustment beyond the mechanical app-label change. This refactor should leave both Module 3 and Module 4 able to resume their normal phase-by-phase work immediately after, with the correct app boundaries this time.

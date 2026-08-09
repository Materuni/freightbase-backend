# Module 1: Accounts & Branches — Memory Log

> Dated, append-only running log. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### 2026-08-09 — Phase A (role-permission layer) implemented

**Who/what:** agent, same-day continuation of the initial audit below. Re-ran the RULES.md §1 re-verification pass before writing code (same day as the audit, but the phase checklist's git-log/spot-check items were still explicitly unchecked, so treated as not-yet-done rather than assumed-fine).

**Re-verification pass (RULES.md §1):**
- `git log --oneline -- apps/accounts` in both repos: Thosmamis's most recent accounts-relevant commit predates the audit; Freightbase's most recent commit (`cf66981`, in-app notifications) doesn't touch `apps/accounts`. Nothing changed since the audit.
- Spot-checked: Thosmamis `core/permissions.py` in full (confirmed `IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager`, and ~20 other permission classes exist and behave as the doc described — job_title-based, not permission-based, for the archetype-relevant ones); Thosmamis `apps/accounts/models/user.py` (confirmed `is_hod`/`is_md`/`is_finance`/`is_head_of_finance`/`JOB_TITLE_CHOICES` exactly as characterized); Thosmamis `apps/accounts/views/organization_views.py::BranchTransactionApprovalView` (confirmed the inline `is_head_of_finance()` gate, not a separate permission class, for the approve/reject endpoint specifically); Freightbase `apps/accounts/models/membership.py` and `apps/accounts/views/team.py` (confirmed `Membership.ROLE_CHOICES` was exactly `owner`/`admin`/`staff`/`viewer` with no archetype concept, and `TeamMemberView.patch()`'s last-owner-protection pattern, before adding to it). All of the existing doc's claims held up — no corrections needed.
- Note for next time: my first grep for the Thosmamis permission classes only searched `apps/`, not the repo root, and came back empty — a false "these don't exist as classes" scare that a wider grep (`core/permissions.py`) immediately resolved. Search the whole repo, not just the app directories, before concluding something's absent.

**Decisions made this phase:**
- **`Membership.archetype`, not overloading `role`.** Went with the "new field" option `phases.md` explicitly left open, not folding archetypes into `ROLE_CHOICES`. Reason: `design.md`'s permission matrix says Owner/Admin get transaction-approval "unless also Head of Finance" — that phrasing only makes sense if a person can hold a workspace role and an operational archetype simultaneously (e.g. owner *and* finance), which a single-select role field can't represent. `role` keeps governing workspace/team/billing management (unchanged); `archetype` (`none`/`hod`/`finance`) governs approval authority, mirroring Thosmamis's job_title dimension. Documented in `design.md` §4.
- **`is_head_of_finance(tenant)` == `archetype == 'finance'`, full stop.** Thosmamis derives this from HOD-of-Finance-department (`is_hod()` AND `department.code in ('FIN','FINANCE')`) — a two-dimensional check. Freightbase has no Department model yet (that's Phase D) and rules.md already scoped archetypes down to a fixed set for launch, so the finance archetype directly carries head-of-finance authority rather than requiring a second department check. This is the launch-scope simplification rules.md anticipated, not an accidental weakening — Owner/Admin still get nothing for free.
- **MD-equivalent == `role == 'owner'`.** Freightbase has no separate "MD" concept; Owner is the workspace's top authority and the natural analogue.
- **`IsOwnerOrHOD` includes `role == 'admin'`**, unlike Thosmamis's `IsMDorHOD` (MD/HOD only, no "admin" concept in a single-tenant system). Freightbase already treats owner/admin as one management tier elsewhere (`TeamView._is_admin`), so excluding admin here would be a new, undocumented distinction rather than a port.
- **Platform admins (`User.is_platform_admin`) bypass all three new permission classes**, matching the existing bypass in `IsTenantMember` and Thosmamis's superuser-bypass convention (`_is_elevated_user`) — a platform-support escape hatch, not a weakening of the tenant-facing rule.
- **`archetype` is settable via the existing `TeamMemberView.patch()`**, not a new endpoint — same owner/admin-only gate that already manages `role`, extended with one more field and a choice-validity check.

**What was built:**
- `apps/accounts/models/membership.py`: `Membership.archetype` field + migration `0004_membership_archetype`.
- `apps/accounts/models/user.py`: `User.is_md/is_hod/is_finance/is_head_of_finance(tenant)`, each resolving a fresh tenant-scoped `Membership` lookup via `_membership_for(tenant)` — no caching, no global check.
- `apps/core/permissions.py`: `IsOwnerOrHOD`, `IsFinance`, `IsHeadOfFinance`, plus a shared `_active_membership(request)` helper.
- `apps/accounts/admin.py`, `apps/accounts/serializers/team.py`, `apps/accounts/views/team.py`: surfaced `archetype` alongside the existing `role` management flow.
- `apps/accounts/tests/test_role_permissions.py`: 18 tests — positive/negative per method and permission class, suspended-membership denial, no-membership denial, cross-tenant isolation at both the model-method and permission-class level, unauthenticated/missing-tenant denial, platform-admin bypass.
- `architecture.md` §3 (role-permission-check block) and `design.md` §4 updated with the concrete field names and Thosmamis→Freightbase mapping table.

**Verification:** Full suite (`pytest` at repo root, not just the new file) — 26 passed (8 pre-existing + 18 new), 0 failures, 0 regressions. Local dev env stood up for this session: venv + `requirements/development.txt`, `.env` pointing at the pre-existing local `freightbase` Postgres DB (not Docker — Docker isn't installed on this machine; used the native `psql` install instead), `migrate_schemas --shared` applied cleanly including the new migration.

**Next steps:** Phase B (Branch model) is now unblocked. Per `rules.md`, coordinate Phase B's timing with Module 8's Phase 0 (fund-validation) rather than building Branch in isolation.

---

### 2026-08-09 — Initial deep audit + 6-file kit built

**Who/what:** agent deep-audit pass, full views/serializers/models re-pass (not just models), followed by conversion into the `prd.md`/`architecture.md`/`design.md`/`phases.md`/`rules.md`/`memory.md` structure.

**What was checked:**
- Thosmamis: `apps/accounts/models` (User, Membership, Branch, BranchTransaction, Department/JobCategory), `apps/accounts/views/organization_views.py` (`BranchTransactionApprovalView`, lines ~1118-1330 — atomic, `select_for_update`-locked, before/after balance snapshotting, paired `transfer_in` record on transfer approval), role-permission helper methods and DRF permission classes used across other Thosmamis modules.
- Freightbase: `apps/accounts/views/team.py`, `apps/accounts/views/auth.py` — confirmed seat-limit enforcement (`can_add_seat`) and last-owner protection patterns exist and are solid. Confirmed no `Branch`/`BranchTransaction` model exists at all. Confirmed no role-permission layer beyond tenant membership roles (owner/admin/staff/viewer).
- `freightbase/settings/base.py` — confirmed `apps.accounts` is in `SHARED_APPS`.

**What was found:**
- Freightbase's auth/membership foundation (login, seat limits, last-owner protection) is genuinely solid — better in some respects than assumed before this pass.
- The role-permission layer gap is more load-bearing than it first appeared: it isn't just this module's own gap, it's the reason Modules 3/4/5/6/8 all have unauthorized or under-authorized approval actions. Fixing it here removes a whole class of gaps documented in those other modules' docs.
- Branch model is completely absent — not partially built, not stubbed. This is the root cause of Module 8's missing fund-validation (see Module 8's `prd.md` §1 and this doc's cross-reference).
- The shared-app-vs-tenant-app placement question for `Branch` was not previously flagged anywhere — surfaced during this pass, documented in `architecture.md` §1 and §4 as a decision to make explicitly, not accidentally.

**Decisions made:**
- Treat Phase A (role layer) as the true Phase 0 of the entire gap-closure program, not just this module — every other module's phasing assumes it exists.
- Explicitly couple this module's Branch-model phase with Module 8's fund-validation phase in the README's suggested phasing, rather than sequencing them as independent "fast wins."
- Fixed role archetypes (not fully custom per-tenant roles) for launch — scope cut, not a rejected idea; see `rules.md`.

**Next steps / open questions:**
- Confirm currency list and any alias handling requirements with the business before Phase B starts.
- Resolve driver-fields-on-User vs. separate `fleet.Driver` with whoever picks up Module 4 — currently undecided, blocks Phase E only, not Phases A-D.
- Before Phase A actually starts coding, re-run the `RULES.md` §1 re-verification protocol if more than ~2 weeks have passed since 2026-08-09 (git log check, spot-check 2-3 files, don't trust this doc blindly).

---

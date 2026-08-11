# Module 1: Accounts & Branches — Phases

This is the authoritative, checkbox-driven implementation tracker for this module. See `../../RULES.md` §3 for what "done" requires for each phase before moving to the next.

## Verification checklist (completed before Phase A — see RULES.md §1)

- [x] Deep audit pass 2026-08-09: models + views + serializers read directly in both repos (not inferred from models alone)
- [x] Re-check `git log` for both repos before Phase A actually starts, if implementation begins more than ~2 weeks after 2026-08-09 — same-day start (2026-08-09), re-checked anyway: no relevant commits landed in either repo's `apps/accounts` between the audit and Phase A starting.
- [x] Spot-check 2–3 files against this doc's claims before writing code — see `memory.md` 2026-08-09 Phase A entry for what was checked (`core/permissions.py`, `apps/accounts/models/user.py`, Freightbase `apps/accounts/models/`); all of this doc's claims held up against the live code.
- [x] Logged in `memory.md`

## Phase A — Role-permission layer (do first — everything else depends on it)
**Status:** complete (2026-08-09)
**Depends on:** nothing (this is the first phase of the first module)

- [x] Design and implement the role-archetype approach (see `rules.md`); wire into `Membership.role` or a new field — new `Membership.archetype` field (`none`/`hod`/`finance`), kept independent of the existing `role` field (`owner`/`admin`/`staff`/`viewer`) so a user can hold both a workspace role and an operational archetype at once (e.g. owner *and* finance) — see `design.md` §4 and this decision's rationale in `memory.md`.
- [x] Port `is_hod()`/`is_finance()`/`is_md()`/`is_head_of_finance()`-equivalent helper methods onto `User` — `apps/accounts/models/user.py`, each taking an explicit `tenant` argument (shared-schema model, so statelessness would risk cross-tenant leakage — see `architecture.md` §3).
- [x] Add reusable DRF permission classes mirroring `IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager` (naming can differ, but every later module's approval views need something like these to gate on) — `apps/core/permissions.py`: `IsOwnerOrHOD`, `IsFinance`, `IsHeadOfFinance` (the last is the fixed, non-configurable approval gate `design.md` §3 calls for).
- [x] Tests for role-based approval-eligibility checks (positive and negative cases per RULES.md §5) — `apps/accounts/tests/test_role_permissions.py`, 18 tests: positive/negative for every method and permission class, suspended-membership denial, cross-tenant isolation (both at the model-method and permission-class level), platform-admin bypass.
- [x] Data flow documented in `architecture.md` (role-permission-check block already scaffolded there) — updated with concrete field/class names.

## Phase B — Branch model + access control
**Status:** complete (2026-08-09)
**Depends on:** Phase A (uses the role layer for write permissions)

- [x] Decide and document tenant-app placement for `Branch` (see `architecture.md` §4) — new `apps.branches` TENANT_APPS app.
- [x] `Branch` model: fields, currency balances (per tenant-configured currency list — see `rules.md`), parent/sub-branch FK, manager FK — currency set confirmed with the business 2026-08-09: TZS/USD/ZMW with the same aliases as Thosmamis (Tsh/Dollar/Kwacha).
- [x] Migration + admin registration
- [x] Serializer + list/create/detail/update/delete views + urls, gated per the permission matrix in `design.md` — `BranchViewSet`, read: `IsTenantMember`; write: `IsOwnerOrHOD`.
- [x] `authorized_branches` M2M on `User`, plus `can_operate_in_branch()` / `get_accessible_branches() `methods + accessible-branches endpoint — **implemented as a tenant-scoped `BranchAuthorization` junction model in `apps.branches`, not a literal M2M field on `User`.** A M2M on the shared-schema `User` would need its through table in the public schema referencing tenant-private `Branch` rows — structurally unsound for tenant isolation. See `memory.md` and `design.md` §4 for the full reasoning; `User.can_operate_in_branch()`/`get_accessible_branches()` and `GET /api/v1/branches/accessible/` behave exactly as originally specified.
- [x] Tests: branch access checks, cross-tenant isolation for branches specifically — `apps/branches/tests/test_branch.py`, 12 tests, including two that create same-`branch_code` rows in different tenant schemas to prove isolation is structural, not just filtered.

## Phase C — Branch transaction ledger (the larger, easy-to-underestimate piece)
**Status:** complete (2026-08-09)
**Depends on:** Phase B (needs Branch to exist)

- [x] `BranchTransaction` model: type (deposit/transfer_out/transfer_in), currency, amount, balance_before/after snapshot, status, current_status/previous_status, description — plus `destination_branch` FK (necessary for the transfer state machine, not in the original literal field list — see `memory.md`).
- [x] Deposit-creation view/serializer (creates a Pending transaction, doesn't touch balance yet) — `BranchViewSet.deposits`.
- [x] Transfer-creation view/serializer (source/destination branch, Pending) — `BranchViewSet.transfers`. Who may *create* a request (as opposed to approve it) follows design.md §5's permission matrix (Owner/Admin/HOD/Finance, or any staff authorized on the specific branch) — broader than Thosmamis's finance-role-only creation gate; see `memory.md` for why that's treated as an intentional, already-documented design choice rather than a literal port.
- [x] Approval view: Finance-HOD-only, atomic + row-locked (`select_for_update` on source branch), approve path updates balance with before/after snapshot and creates the paired `transfer_in` record on the destination branch for transfers, reject path records a reason without touching balance — `BranchTransactionViewSet.approve`/`.reject`. **Improvement over the Thosmamis source**: both source *and* destination branch rows are locked (in a fixed order, to avoid deadlock) before either balance is touched — Thosmamis's own approval view only locks the source and writes the destination via a plain read-then-write, which is a latent lost-update race on concurrent transfers into the same destination. Closed here; see `memory.md`.
- [x] Daily balance snapshot + stats views, CSV export, branch-balances-summary view — `daily-balance` computed on the fly from `BranchTransaction.balance_after` snapshots rather than a separately-persisted daily-snapshot model (see `memory.md` for why); CSV export added to the existing `transactions` action (`?format=csv`); `balances-summary` implemented.
- [x] Tests: concurrent-transfer race (two transfers from the same branch shouldn't both succeed past the balance), reject path leaves balance untouched, approve path's before/after snapshot is correct, insufficient-balance rejection — `apps/branches/tests/test_transaction.py`, 12 tests including two genuine multi-threaded concurrency tests (transfer race, and a concurrent-deposit lost-update race) against a real Postgres connection per thread.
- [x] Data flow maps for deposit and transfer confirmed accurate in `architecture.md` against the actual implementation (update if it diverged from the plan) — updated; the destination-lock fix is now reflected there.

## Phase D — Department / JobCategory + fuller auth + user management
**Status:** complete (2026-08-09)
**Depends on:** Phase A (role layer for gating)

- [x] `Department`/`JobCategory` models (tenant-scoped) with category choices, full CRUD views — new `apps.departments` app; user↔department assignment via a new tenant-scoped `DepartmentAssignment` junction, not a FK on `Membership` (same cross-schema reasoning as `BranchAuthorization` — see `memory.md`).
- [x] Auth endpoints: logout (token blacklist), password reset request/confirm, verify token — `rest_framework_simplejwt.token_blacklist` added to `SHARED_APPS`. Password reset is a **real** implementation (Django's stateless `PasswordResetTokenGenerator`), unlike Thosmamis's TODO-stub — see `memory.md`. Delivery is server-side logging, not email (no `EMAIL_BACKEND` configured anywhere in this project) or in-app notification (that model is tenant-scoped; this endpoint runs pre-tenant-selection).
- [x] User-management views: deactivate/reactivate (apply last-owner/last-approver protection per `design.md` §6), change password, bulk update, list-by-department, role options — last-approver protection extends the existing `TeamMemberView.patch()` last-owner guard to also cover the last active Finance-archetype member (the one role Module 1's own approval flow has no owner-bypass for). Bulk update applies the same guards to a whole batch atomically.
- [x] ~~driver creation~~ — **removed 2026-08-09, moot**: `fleet.Driver` already exists as a complete, independent model with no relationship to `accounts.User`; there's no User-management driver-creation concern to build. See `memory.md`.
- [x] Tests for each — `apps/departments/tests/test_department.py` (5) + `apps/accounts/tests/test_phase_d.py` (22): logout/blacklist, full password-reset round-trip (including single-use and weak-password rejection), verify-token, change-password, last-approver protection (positive and negative), bulk update (including the owner/finance guard and department assignment), by-department, role-options, cross-tenant isolation for Department/DepartmentAssignment.

## Phase E — Leave requests, client overview
**Status:** ✅ Done (2026-08-11)
**Depends on:** Module 2 (client overview ownership) — resolved: Module 2 owns Client 360, built in its own Phase B

- [x] ~~Resolve driver-fields-on-User-vs-fleet.Driver overlap with Module 4~~ — **resolved 2026-08-09, no action needed**: `fleet.Driver` already exists independently; there was never a competing User-level implementation to reconcile. See `memory.md`.
- [x] `LeaveRequest` model + full two-step approval→payment workflow with state guards + pending-approvals/approved-unpaid list views — **built in `apps.finance`, not `apps.accounts`**: Freightbase's `apps.accounts` is `SHARED_APPS` (public schema), and a per-tenant record referencing a tenant-scoped `Branch` cannot live there. See `rules.md`.
- [x] Client 360 / overview endpoint — **ownership resolved: Module 2**. Built there in Module 2's own Phase B (2026-08-11), once Modules 3/4/5 reached sufficient depth to aggregate from. No work needed on this module's side beyond this resolution note.

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3. All phases (A–E) are now done — see `README.md`'s tracker row.

## Verification checklist (Phase E, 2026-08-11)

- [x] Re-checked `README.md`: Module 2 reached 🟢 (Phase B/Client 360 done) — the Phase E block genuinely cleared
- [x] Read Thosmamis's `apps/accounts/models/leave_request.py` and `views/leave_request_views.py` in full, not summarized
- [x] Found and did not port a real bug: `mark_as_paid()` hardcodes `currency = 'TZS'` regardless of actual currency — see `rules.md`
- [x] Logged this verification pass in `memory.md`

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
**Status:** not started
**Depends on:** Phase A (uses the role layer for write permissions)

- [ ] Decide and document tenant-app placement for `Branch` (see `architecture.md` §4)
- [ ] `Branch` model: fields, currency balances (per tenant-configured currency list — see `rules.md`), parent/sub-branch FK, manager FK
- [ ] Migration + admin registration
- [ ] Serializer + list/create/detail/update/delete views + urls, gated per the permission matrix in `design.md`
- [ ] `authorized_branches` M2M on `User`, plus `can_operate_in_branch()` / `get_accessible_branches()` methods + accessible-branches endpoint
- [ ] Tests: branch access checks, cross-tenant isolation for branches specifically

## Phase C — Branch transaction ledger (the larger, easy-to-underestimate piece)
**Status:** not started
**Depends on:** Phase B (needs Branch to exist)

- [ ] `BranchTransaction` model: type (deposit/transfer_out/transfer_in), currency, amount, balance_before/after snapshot, status, current_status/previous_status, description
- [ ] Deposit-creation view/serializer (creates a Pending transaction, doesn't touch balance yet)
- [ ] Transfer-creation view/serializer (source/destination branch, Pending)
- [ ] Approval view: Finance-HOD-only, atomic + row-locked (`select_for_update` on source branch), approve path updates balance with before/after snapshot and creates the paired `transfer_in` record on the destination branch for transfers, reject path records a reason without touching balance
- [ ] Daily balance snapshot + stats views, CSV export, branch-balances-summary view
- [ ] Tests: concurrent-transfer race (two transfers from the same branch shouldn't both succeed past the balance), reject path leaves balance untouched, approve path's before/after snapshot is correct, insufficient-balance rejection
- [ ] Data flow maps for deposit and transfer confirmed accurate in `architecture.md` against the actual implementation (update if it diverged from the plan)

## Phase D — Department / JobCategory + fuller auth + user management
**Status:** not started
**Depends on:** Phase A (role layer for gating)

- [ ] `Department`/`JobCategory` models (tenant-scoped) with category choices, full CRUD views
- [ ] Auth endpoints: logout (token blacklist), password reset request/confirm, verify token
- [ ] User-management views: deactivate/reactivate (apply last-owner/last-approver protection per `design.md` §6), change password, bulk update, list-by-department, role options, driver creation
- [ ] Tests for each

## Phase E — Driver fields, leave requests, client overview (deferred — see prd.md §2 scope)
**Status:** not started, deliberately deferred
**Depends on:** Phase A; Module 4 (driver-field placement decision); Module 2 (client overview ownership)

- [ ] Resolve driver-fields-on-User-vs-fleet.Driver overlap with Module 4
- [ ] Leave request model + full two-step approval→payment workflow with state guards + pending-approvals/approved-unpaid list views
- [ ] Client 360 / overview endpoint — cross-reference Module 2, decide ownership

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

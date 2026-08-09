# Module 1: Accounts & Branches

**Status:** 🟡 Partial — auth/membership solid, org structure and branch ledger missing entirely
**Owner:** _unassigned_
**Thosmamis reference:** `apps/accounts/{models/{user.py, organization.py, branch_transaction.py, leave_request.py}, views/{auth_views.py, user_views.py, organization_views.py, leave_request_views.py}, serializers/, services/client_overview_service.py}`
**Freightbase location:** `apps/accounts/{models/{user.py, membership.py, login_handoff.py}, views/{auth.py, team.py}, serializers/}`
**Verification:** models + views + serializers read directly in both repos (not inferred from models alone)

## Current state in Freightbase

What exists is well built and, in one respect, ahead of Thosmamis: `User`, `Membership` (User↔Tenant with owner/admin/staff/viewer role, correctly living in the public schema so login can resolve tenant before switching schema), `LoginHandoff`. Auth views cover login, refresh, `me`, workspace resolution, subdomain check, tenant registration. `TeamView`/`TeamMemberView` handle member invite/role/status management with real seat-limit enforcement (`billing.services.can_add_seat` — returns HTTP 402 when a plan's team-member cap is hit) and last-owner protection (can't demote/suspend the only active owner) — this is genuinely good SaaS-specific logic Thosmamis never needed and doesn't have.

What's absent is larger than the models-only pass showed. Reading Thosmamis's actual view files revealed two more layers of missing surface area beyond "no Branch model":

1. **A full branch transaction ledger with its own approval workflow**, not just a balance field. `organization_views.py` (1,300+ lines) implements: branch deposit creation, branch-to-branch transfer creation, a dedicated `BranchTransactionApprovalView` gated to `is_head_of_finance()` only (with reject/approve paths, balance before/after snapshotting, row-level locking via `select_for_update` on the source branch, and a paired `transfer_in` record created on the destination branch), a CSV export view, daily-balance snapshot/stats views, and a branch-balances summary view. This is a real mini-ledger subsystem, not a field on a model.
2. **A fuller auth surface**: password reset request/confirm, token verify, and logout — none of which exist in Freightbase's `auth.py` today (only login, refresh, me, register, resolve-workspace, check-subdomain, handoff).
3. **A leave-request module with its own two-step workflow** (`LeaveRequestApprovalView` gated to `IsMDorHOD`, then `LeaveRequestPaymentView` gated to `IsAccountant`, with state checks — can't pay before approved, can't double-pay) — entirely absent from Freightbase, not just the model.
4. **User management breadth**: Thosmamis has dedicated `DriverCreateView` (permission: `IsMDorHODorTransportationManager`), `UserDeactivateView`/`UserReactivateView`, `ChangePasswordView`, `UsersByDepartmentView`, `DriversListView`, `UserRoleOptionsView`, `UserBulkUpdateView`. Freightbase's `TeamView` only covers tenant membership (invite/role/status) — there's no equivalent employee-profile management surface (deactivate/reactivate, bulk update, department-scoped listing, driver creation) at all.
5. Thosmamis also has a **Client 360 / client-overview service** (`services/client_overview_service.py`, `ClientOverviewView` gated to a `CanViewClient360` permission) — a cross-module aggregation view (client + their files/trips/finance at a glance). No equivalent found in Freightbase's `directory` or `accounts` apps — flagged here since it doesn't map to a single existing module doc (see Module 2 for the cross-reference).

Since branches are referenced by clearance files, trips, cash requests, and salary in Thosmamis, this remains a foundational gap — most other modules' work is blocked on both the Branch *model* and this ledger/approval surface existing. **In particular, Module 8 (Cash Management) cannot do its actual job — validating and debiting real money against a branch balance — until Branch exists here.** `CashRequest.record_payment()` currently just increments a counter with no funds check at all; the fix for that lives in both modules at once (Branch's balance/debit methods here, `CashRequest`'s `branch` FK and payment-validation logic there). Plan and likely build these together rather than treating Module 8 as an independent "near-complete, fast win" — see Module 8's doc for the full picture.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Branch model | Multi-currency balances (TZS/USD/ZMW), hierarchical parent/sub-branch, manager, `authorized_users` M2M, balance update/transfer methods | Nothing | P0 |
| Branch transaction ledger + approval | Deposit/transfer creation, `BranchTransactionApprovalView` (Finance-HOD-only, atomic, locked, before/after snapshot, paired transfer_in record), CSV export, daily balance snapshot/stats views | Nothing | P0 — this is a distinct, larger piece of work than "add a Branch model" |
| Branch access control | `user.can_operate_in_branch()`, `get_accessible_branches()`, `UserAccessibleBranchesView` | Nothing (only tenant-level `Membership`, no sub-tenant scoping) | P0 |
| Department / JobCategory | Org hierarchy with categories (Operations, Finance, Declaration, etc.), full CRUD views | Nothing (roles are flat: owner/admin/staff/viewer) | P1 |
| Job titles / role-driven permission classes | `JOB_TITLE_CHOICES` backing `is_hod()`, `is_finance()`, `is_md()`, plus dedicated DRF permission classes (`IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager`) reused across accounts, leave, and (per other modules) cash/finance/fuel approval views | Nothing — Freightbase has no equivalent permission-class layer yet, only `IsTenantMember`/`HasEntitlement` (tenant-level, not role-level) | P0 (blocks every approval workflow in every other module) |
| Auth surface | Login, refresh, me, logout, password reset request/confirm, verify token | Login, refresh, me, register, resolve-workspace, check-subdomain, handoff — **no logout, no password reset, no token verify** | P1 |
| User management views | Deactivate/reactivate, change password, bulk update, list-by-department, role options, driver creation | Only `TeamView`/`TeamMemberView` (membership invite/role/status) — no employee-profile-management surface | P1 |
| Driver fields on User | `is_driver`, `driver_status`, license number/dates, `is_available_for_trip()`, dedicated `DriverCreateView` | Separate `fleet.Driver` model exists instead (see Module 4) — decide which pattern Freightbase keeps | P1 |
| Leave requests (full workflow) | Model + list/create/detail/update/delete + two-step approval→payment workflow with state guards, pending-approvals and approved-unpaid list views | Nothing | P2 |
| Client 360 / overview service | `ClientOverviewView` + `client_overview_service.py`, gated by `CanViewClient360` | Nothing found in `directory` or `accounts` | P2 — cross-reference with Module 2 |

## Freightbase pattern worth keeping (found only by reading the actual view code)
`TeamView.post()`'s seat-limit check (`can_add_seat`) and `TeamMemberView.patch()`'s last-owner-protection logic are exactly the kind of SaaS-specific safeguard Thosmamis never needed. When porting Thosmamis's user-management views (deactivate/reactivate/bulk update), carry this pattern forward rather than porting Thosmamis's versions verbatim — e.g. deactivating a user should probably also check they're not the last owner/HOD-equivalent for a required approval role.

## Tenant-configuration decisions

- [ ] **Currency list per branch/tenant.** Thosmamis hardcodes TZS/USD/ZMW. Freightbase should make the branch's supported currencies tenant-configurable (a tenant serving only Tanzania shouldn't need Zambian Kwacha fields) — but keep a sane default set so onboarding isn't a currency-configuration chore.
- [ ] **Job titles / approval roles.** Thosmamis's `JOB_TITLE_CHOICES` and the methods built on them (`is_hod`, `is_finance`, `is_md`, `can_approve_requests`) encode this one company's org chart. Decide: keep a fixed set of role *archetypes* (HOD, Finance approver, MD-equivalent) that map onto Freightbase's `Membership.role`, or let each tenant define custom approval roles. Recommendation: start with fixed archetypes mapped to `owner`/`admin`/`staff` — custom roles are a Phase-3-or-later feature, not a parity requirement.
- [ ] **Branch hierarchy depth.** Decide if unlimited parent/sub-branch nesting (as in Thosmamis) is needed, or if one level (branch, no sub-branches) is enough for most tenants at launch.

## Implementation checklist

**Phase A — Role-permission layer (do first — everything else depends on it)**
- [ ] Design and implement the role-archetype approach from the decision above; wire into `Membership.role` or a new field
- [ ] Port `is_hod()`/`is_finance()`/`is_md()`/`is_head_of_finance()`-equivalent helper methods onto `User`
- [ ] Add reusable DRF permission classes mirroring `IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager` (naming can differ, but every later module's approval views need something like these to gate on)
- [ ] Tests for role-based approval-eligibility checks

**Phase B — Branch model + access control**
- [ ] `apps/accounts/models/branch.py` (or new `apps/directory` submodule — decide placement): port `Branch` fields, currency balances (per tenant-configured currency list, not hardcoded), parent/sub-branch FK, manager FK
- [ ] Migration + admin registration
- [ ] Serializer + list/create/detail/update/delete views + urls, gated by `IsTenantMember`
- [ ] `authorized_branches` M2M on `User`, plus `can_operate_in_branch()` / `get_accessible_branches()` methods + `UserAccessibleBranchesView`
- [ ] Tests: branch access checks, cross-tenant isolation for branches specifically

**Phase C — Branch transaction ledger (the larger, easy-to-underestimate piece)**
- [ ] `BranchTransaction` model: type (deposit/transfer_out/transfer_in), currency, amount, balance_before/after snapshot, status, current_status/previous_status, description
- [ ] Deposit-creation view/serializer (creates a Pending transaction, doesn't touch balance yet)
- [ ] Transfer-creation view/serializer (source/destination branch, Pending)
- [ ] Approval view: Finance-HOD-only (per Phase A's role layer), atomic + row-locked (`select_for_update` on source branch), approve path updates balance with before/after snapshot and creates the paired `transfer_in` record on the destination branch for transfers, reject path records a reason without touching balance
- [ ] Daily balance snapshot + stats views, CSV export, branch-balances-summary view
- [ ] Tests: concurrent-transfer race (two transfers from the same branch shouldn't both succeed past the balance), reject path leaves balance untouched, approve path's before/after snapshot is correct, insufficient-balance rejection

**Phase D — Department / JobCategory + fuller auth + user management**
- [ ] `Department`/`JobCategory` models (tenant-scoped) with category choices, full CRUD views
- [ ] Add missing auth endpoints: logout (token blacklist if using `simplejwt` blacklist app), password reset request/confirm, verify token
- [ ] Add missing user-management views: deactivate/reactivate (apply the last-owner/last-approver protection pattern noted above), change password, bulk update, list-by-department, role options, driver creation
- [ ] Tests for each

**Phase E — Driver fields & leave requests & client overview**
- [ ] Resolve overlap with `fleet.Driver` (Module 4) — either merge driver fields onto `User` as Thosmamis does, or keep `fleet.Driver` separate and document why Freightbase diverges here
- [ ] Leave request model + full two-step approval→payment workflow with state guards (mirror Thosmamis's checks: can't pay unapproved, can't double-pay, amount must be > 0) + pending-approvals/approved-unpaid list views (can defer to Phase 3 given lower business criticality)
- [ ] Client 360 / overview endpoint — cross-reference Module 2 before building, decide which app owns it

## Acceptance criteria
- [ ] A tenant can create branches, assign users to them, and see per-branch multi-currency balances
- [ ] A branch deposit or transfer requires Finance-HOD approval, correctly updates balances with an auditable before/after trail, and can't be pushed negative even under concurrent requests
- [ ] Approval-eligibility checks (HOD/Finance/MD-equivalent) work and are covered by tests, and are reusable by other modules' approval views (Cash, Finance, Fuel)
- [ ] Every downstream module doc that says "blocked by Module 1" can proceed

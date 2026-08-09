# Module 1: Accounts & Branches

**Status:** 🟡 Partial — auth/membership solid, org structure missing entirely
**Owner:** _unassigned_
**Thosmamis reference:** `apps/accounts/models/{user.py, organization.py, branch_transaction.py, leave_request.py}`
**Freightbase location:** `apps/accounts/models/{user.py, membership.py, login_handoff.py}`

## Current state in Freightbase

What exists is well built: `User` (custom auth), `Membership` (User↔Tenant with owner/admin/staff/viewer role, correctly living in the public schema so login can resolve tenant before switching schema), `LoginHandoff`. Auth views cover login, refresh, me, workspace resolution, and a team management endpoint (`TeamView`, `TeamMemberView`).

What's entirely absent: **there is no Branch or Department model in Freightbase at all.** Thosmamis's `Branch` (multi-currency balances, parent/sub-branch hierarchy, manager, authorized-users access list) and `Department`/`JobCategory` (org structure, job titles) have no equivalent. Since branches are referenced by clearance files, trips, cash requests, and salary in Thosmamis, this is a foundational gap — most other modules' Phase 2 work is blocked on this existing.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Branch model | Multi-currency balances (TZS/USD/ZMW), hierarchical parent/sub-branch, manager, `authorized_users` M2M, balance update/transfer methods | Nothing | P0 |
| Branch access control | `user.can_operate_in_branch()`, `get_accessible_branches()` | Nothing (only tenant-level `Membership`, no sub-tenant scoping) | P0 |
| Department / JobCategory | Org hierarchy with categories (Operations, Finance, Declaration, etc.) | Nothing (roles are flat: owner/admin/staff/viewer) | P1 |
| Job titles | `JOB_TITLE_CHOICES` (MD, HOD, Cashier, Accounts, Driver, etc.) drives approval logic (`is_hod()`, `is_finance()`, `is_md()`) throughout Thosmamis | Nothing — Freightbase has no equivalent of role-driven approval logic yet | P0 (blocks finance, cash, fuel approval workflows) |
| Driver fields on User | `is_driver`, `driver_status`, license number/dates, `is_available_for_trip()` | Separate `fleet.Driver` model exists instead (see Module 4) — decide which pattern Freightbase keeps | P1 |
| Leave requests | `leave_request.py` | Nothing | P2 |
| `BranchTransaction` (balance audit trail) | Exists | Nothing | P1 (depends on Branch existing first) |

## Tenant-configuration decisions

- [ ] **Currency list per branch/tenant.** Thosmamis hardcodes TZS/USD/ZMW. Freightbase should make the branch's supported currencies tenant-configurable (a tenant serving only Tanzania shouldn't need Zambian Kwacha fields) — but keep a sane default set so onboarding isn't a currency-configuration chore.
- [ ] **Job titles / approval roles.** Thosmamis's `JOB_TITLE_CHOICES` and the methods built on them (`is_hod`, `is_finance`, `is_md`, `can_approve_requests`) encode this one company's org chart. Decide: keep a fixed set of role *archetypes* (HOD, Finance approver, MD-equivalent) that map onto Freightbase's `Membership.role`, or let each tenant define custom approval roles. Recommendation: start with fixed archetypes mapped to `owner`/`admin`/`staff` — custom roles are a Phase-3-or-later feature, not a parity requirement.
- [ ] **Branch hierarchy depth.** Decide if unlimited parent/sub-branch nesting (as in Thosmamis) is needed, or if one level (branch, no sub-branches) is enough for most tenants at launch.

## Implementation checklist

**Phase A — Branch model**
- [ ] `apps/accounts/models/branch.py` (or new `apps/directory` submodule — decide placement): port `Branch` fields, currency balances (per tenant-configured currency list, not hardcoded), parent/sub-branch FK, manager FK
- [ ] `BranchTransaction` model for balance audit trail
- [ ] Migration + admin registration
- [ ] Serializer + `BranchViewSet` + urls, gated by `IsTenantMember`
- [ ] `authorized_branches` M2M on `User`, plus `can_operate_in_branch()` / `get_accessible_branches()` methods ported
- [ ] Tests: balance update (add/subtract), insufficient-balance rejection, branch access checks, cross-tenant isolation for branches specifically

**Phase B — Department / role archetypes**
- [ ] `Department` model (tenant-scoped) with category choices
- [ ] Decide and implement the role-archetype approach from the decision above; wire into `Membership` or a new field
- [ ] Port `is_hod()`/`is_finance()`/`is_md()`-equivalent helper methods onto `User` or a service, used by Cash/Finance/Fuel approval logic later
- [ ] Tests for role-based approval-eligibility checks

**Phase C — Driver fields & leave requests**
- [ ] Resolve overlap with `fleet.Driver` (Module 4) — either merge driver fields onto `User` as Thosmamis does, or keep `fleet.Driver` separate and document why Freightbase diverges here
- [ ] Leave request model + endpoints (can be deferred to Phase 3 given lower business criticality)

## Acceptance criteria
- [ ] A tenant can create branches, assign users to them, and see per-branch multi-currency balances
- [ ] Approval-eligibility checks (HOD/Finance/MD-equivalent) work and are covered by tests
- [ ] Every downstream module doc that says "blocked by Module 1" can proceed

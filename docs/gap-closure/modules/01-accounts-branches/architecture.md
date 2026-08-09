# Module 1: Accounts & Branches — Architecture

## 1. System context

Accounts & Branches is a **shared-schema module** (`apps.accounts` lives in `SHARED_APPS`, per `freightbase/settings/base.py`) — `User` and `Membership` are visible across all tenant schemas from the public schema, which is why `Membership` can resolve which tenant a user belongs to before the request switches schema. **Branch, however, is tenant data** (each tenant's branches are their own) and must live in a tenant-scoped app or be explicitly tenant-filtered if it stays in `accounts` — this is a placement decision to make explicitly in `design.md`, not an accident of where the model file happens to sit.

| Relationship | Module | Nature |
|---|---|---|
| Blocks | Module 3, 4, 5, 6 | Role-permission layer required for their approval-gated actions |
| Blocks | Module 8 | Branch model + ledger required for real fund validation/debit |
| Blocks | Module 2 | Client 360 overview endpoint ownership TBD between these two |
| Reads from | Module 1 (Membership) | `billing.services.can_add_seat` reads plan seat cap when inviting a member |

## 2. Data model

| Model | Key fields | FKs to other apps |
|---|---|---|
| `User` | email (login), driver fields (TBD placement, see `rules.md`) | — (shared schema) |
| `Membership` | user, tenant, role (owner/admin/staff/viewer), status | `tenants.Tenant` |
| `Branch` *(new)* | name, branch_code, country, balance_<currency> per configured currency, is_head_office, parent_branch (self FK), manager (User FK), authorized_users (User M2M) | tenant-scoped |
| `BranchTransaction` *(new)* | branch FK, transaction_type (deposit/transfer_out/transfer_in), currency, amount, status, current_status/previous_status, balance_before, balance_after, description | `Branch` |
| `Department` / `JobCategory` *(new)* | name, code, category choices; JobCategory FK to Department | tenant-scoped |

## 3. Data flow maps

### Branch deposit — create and approve

- **Source**: `POST /api/v1/branches/<id>/deposits/` (staff member creates a deposit request) → `POST /api/v1/branch-transactions/<id>/approve/` (Finance HOD approves)
- **Used by / read by**: `BranchTransaction.CURRENCY_BALANCE_FIELD_MAP` (resolves currency → the correct `Branch.balance_<currency>` field); role-permission layer checks `user.is_head_of_finance()` before allowing the approval call to proceed at all
- **Altered by / written to**: On create — a `BranchTransaction` row is written with `status='Pending'`, no balance touched yet. On approve — 1. `Branch.balance_<currency>` incremented by the transaction amount (inside `select_for_update`-locked atomic block on the branch row). 2. `BranchTransaction.balance_before`/`balance_after` snapshot recorded. 3. `BranchTransaction.current_status` → `'Approved'`, `status` → `'Active'`. On reject — only `current_status`/`status`/`description` (reason appended) are written; balance is untouched.
- **Final destination**: Updated `Branch` balance feeds Module 8's fund-validation check on every subsequent cash request payment against this branch, and Module 12's dashboard branch-balance KPIs.
- **Tenant isolation check**: `Branch`/`BranchTransaction` querysets must filter by `request.tenant` (tenant-scoped app) — verify this explicitly in tests once the model's app placement (`design.md`) is decided; this is not automatic the way schema isolation is for a straightforward tenant-app model, if placement ends up needing extra scoping.

### Branch-to-branch transfer — create and approve

- **Source**: `POST /api/v1/branches/<id>/transfers/` (source + destination branch, amount, currency) → `POST /api/v1/branch-transactions/<id>/approve/`
- **Used by / read by**: Same role check as deposit. Both source and destination `Branch` rows are read; source is locked with `select_for_update` before the balance comparison to prevent a race where two concurrent transfers both pass an insufficient-balance check against a stale read.
- **Altered by / written to**: On approve — 1. Source `Branch.balance_<currency>` decremented (rejected with `InsufficientBalance` if this would go negative — checked against the *locked* read, not the pre-lock read). 2. Destination `Branch.balance_<currency>` incremented. 3. The original `BranchTransaction` (transfer_out) updated with before/after snapshot and `current_status='Approved'`. 4. A **new, paired** `BranchTransaction` (transfer_in) created on the destination branch with its own before/after snapshot.
- **Final destination**: Same as deposit — both branches' updated balances feed Module 8 and Module 12.
- **Tenant isolation check**: Both source and destination branches must be confirmed to belong to the requesting user's tenant before any balance mutation — a transfer request naming a destination branch ID must not be trusted blindly; verify it's tenant-scoped, not just "exists."

### Role-permission check — used by other modules (not this module's own data, but this module's exported logic)

**Implemented 2026-08-09 (Phase A).** `User.is_md(tenant)` returns `Membership.role == 'owner'`; `is_hod(tenant)` returns `Membership.archetype == 'hod'`; `is_finance(tenant)` and `is_head_of_finance(tenant)` both return `Membership.archetype == 'finance'` (see `design.md` §4 for why the finance archetype directly grants head-of-finance authority, no separate department dimension). DRF permission classes `IsOwnerOrHOD`, `IsFinance`, `IsHeadOfFinance` (`apps/core/permissions.py`) wrap these for `permission_classes = [...]` use, mirroring Thosmamis's `IsMDorHOD`/`IsAccountant`/`is_head_of_finance()` gate.

- **Source**: Any approval-gated view in Modules 3/4/5/6/8 calling `IsOwnerOrHOD`/`IsFinance`/`IsHeadOfFinance` as a `permission_classes` entry, or calling `user.is_hod(tenant)`/`is_finance(tenant)`/`is_md(tenant)`/`is_head_of_finance(tenant)` directly for finer-grained in-view checks.
- **Used by / read by**: `Membership.role` and `Membership.archetype` for the row matching `(request.user, request.tenant, status='active')` — resolved fresh per request via `User._membership_for(tenant)` / `apps.core.permissions._active_membership(request)`, never cached on the user object.
- **Altered by / written to**: Nothing — this is a read-only check, not a data mutation. Document here anyway because it's a dependency every other module's data flow map should cite rather than re-derive. (`Membership.archetype` itself is written by `TeamMemberView.patch()`, owner/admin only — same endpoint that already manages `role`.)
- **Final destination**: A boolean allow/deny that gates whether a *different* module's write (approve a loan, process a fuel order, advance a clearance file) is allowed to proceed.
- **Tenant isolation check**: Every check is scoped to `Membership.objects.filter(user=..., tenant=request.tenant, status='active')` — a user who's HOD at tenant A gets `None` back (and therefore `False` from every check) when evaluated against tenant B, since no Membership row exists there. Covered by `apps/accounts/tests/test_role_permissions.py::test_role_and_archetype_are_scoped_per_tenant_not_globally` and `::test_permission_classes_deny_when_membership_belongs_to_other_tenant`. Platform admins (`User.is_platform_admin`) bypass all three permission classes, matching the existing bypass in `IsTenantMember`.

## 4. Multi-tenancy considerations

`User` and `Membership` are shared-schema (public) by design — this is correct and matches the login-before-schema-switch requirement. `Branch`, `BranchTransaction`, `Department`, `JobCategory` should be tenant-scoped (private schema) — decide and document the exact app placement in `design.md` before building, since accounts currently being a shared app means a new tenant-scoped model can't simply live in `apps.accounts` without either (a) moving it to a tenant app, or (b) adding it to accounts but with careful explicit tenant filtering, which is more error-prone than schema isolation and should be avoided if a tenant-app placement is reasonably available.

## 5. Known architectural decisions & trade-offs

- **Driver fields on User vs. separate `fleet.Driver`**: undecided as of this writing — see `rules.md` and Module 4's docs. Affects whether `is_available_for_trip()`-style methods live here or in `fleet`.
- **Role archetypes vs. custom per-tenant roles**: decided — fixed archetypes for launch, see `rules.md` §Tenant-configuration decisions for the reasoning.

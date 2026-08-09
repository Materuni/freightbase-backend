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
| `Branch` *(new, Phase B — `apps.branches`)* | name, branch_code, country, balance_tzs/balance_usd/balance_kwacha (fixed set, confirmed with the business 2026-08-09), is_head_office, parent_branch (self FK), manager (`accounts.User` FK) | tenant-scoped |
| `BranchAuthorization` *(new, Phase B — `apps.branches`)* | branch FK, user (`accounts.User` FK) — replaces the originally-planned `User.authorized_branches` M2M; see §4 | tenant-scoped |
| `BranchTransaction` *(Phase C, extended same day for Module 8)* | branch FK, transaction_type (deposit/transfer_out/transfer_in/expense/external_payment), currency, amount, status, current_status/previous_status, balance_before, balance_after, description, generic `source` (content_type/object_id — links an expense/external_payment back to the module that initiated it, e.g. `cash.CashRequest`) | `Branch`; generic to any app |
| `Department` / `JobCategory` *(new)* | name, code, category choices; JobCategory FK to Department | tenant-scoped |

## 3. Data flow maps

### Branch deposit — create and approve

**Implemented 2026-08-09 (Phase C).**

- **Source**: `POST /api/v1/branches/<id>/deposits/` (`BranchViewSet.deposits` — staff member creates a deposit request) → `POST /api/v1/branch-transactions/<id>/approve/` (`BranchTransactionViewSet.approve` — Finance HOD approves)
- **Used by / read by**: `apps.branches.currency.normalize_currency` (resolves any accepted alias to a canonical code before storage); `Branch.CURRENCY_BALANCE_FIELD_MAP` (resolves currency → the correct `Branch.balance_<currency>` field at approval time); `IsHeadOfFinance` (wraps `user.is_head_of_finance(tenant)`) gates the approval call itself, not just an in-view check
- **Altered by / written to**: On create — a `BranchTransaction` row is written with `status='Pending'`, no balance touched yet. On approve — 1. `Branch` row `select_for_update()`-locked, then `Branch.balance_<currency>` incremented by the transaction amount via `Branch.update_balance()` (inside the same atomic block as the lock — this lock exists for deposits too, not just transfers, closing a lost-update race between two deposits approved concurrently on the same branch/currency; see `memory.md`). 2. `BranchTransaction.balance_before`/`balance_after` snapshot recorded from the locked read. 3. `BranchTransaction.current_status` → `'Approved'`, `status` → `'Active'`, `decided_by` set. On reject — only `current_status`/`status`/`description` (reason appended)/`decided_by` are written; balance is untouched.
- **Final destination**: Updated `Branch` balance feeds Module 8's fund-validation check on every subsequent cash request payment against this branch, and Module 12's dashboard branch-balance KPIs (both still pending).
- **Tenant isolation check**: Automatic via schema isolation, not manual filtering — `Branch`/`BranchTransaction` live in `apps.branches`, a genuine `TENANT_APPS` entry, so their querysets only ever see the currently-active tenant schema's rows. Confirmed in `apps/branches/tests/test_branch.py::test_branch_rows_isolated_across_tenant_schemas`.

### Branch-to-branch transfer — create and approve

**Implemented 2026-08-09 (Phase C).**

- **Source**: `POST /api/v1/branches/<id>/transfers/` (`BranchViewSet.transfers` — source + destination branch, amount, currency) → `POST /api/v1/branch-transactions/<id>/approve/`
- **Used by / read by**: Same `IsHeadOfFinance` gate as deposit. Both source and destination `Branch` rows are read; **both are locked** with `select_for_update()`, in a fixed ascending-id order (so two concurrent transfers touching the same branch pair can never deadlock by locking in opposite order), before either balance is read or compared.
- **Altered by / written to**: On approve — 1. Source `Branch.balance_<currency>` decremented via `Branch.update_balance(..., operation="subtract")` (raises `InsufficientBalance`, surfaced as 400, if this would go negative — checked against the *locked* read). 2. Destination `Branch.balance_<currency>` incremented via `Branch.update_balance(..., operation="add")` — also against the *locked* read, not a stale one. 3. The original `BranchTransaction` (transfer_out) updated with before/after snapshot and `current_status='Approved'`. 4. A **new, paired** `BranchTransaction` (transfer_in) created on the destination branch with its own before/after snapshot.
- **Deviation from the Thosmamis source, deliberate**: Thosmamis's `BranchTransactionApprovalView` only locks the *source* branch; the destination is credited via a plain read-then-write with no lock at all — a latent lost-update race if two transfers land on the same destination concurrently (one credit can silently overwrite the other). Locking both branches here closes that gap; see `apps/branches/tests/test_transaction.py::test_concurrent_transfers_do_not_oversell_branch_balance` and `::test_concurrent_deposit_approvals_do_not_lose_an_update` for the tests proving the fix under real concurrent threads.
- **Final destination**: Same as deposit — both branches' updated balances feed Module 8 and Module 12.
- **Tenant isolation check**: `destination_branch` is a `PrimaryKeyRelatedField(queryset=Branch.objects.all())` — since `Branch.objects` is already schema-scoped, a destination ID from another tenant simply cannot resolve (doesn't exist in this schema's `Branch` table), so there's no separate "confirm same tenant" check to remember — it's the same schema-isolation guarantee as the read path, not a second mechanism that could be forgotten.

### Role-permission check — used by other modules (not this module's own data, but this module's exported logic)

**Implemented 2026-08-09 (Phase A).** `User.is_md(tenant)` returns `Membership.role == 'owner'`; `is_hod(tenant)` returns `Membership.archetype == 'hod'`; `is_finance(tenant)` and `is_head_of_finance(tenant)` both return `Membership.archetype == 'finance'` (see `design.md` §4 for why the finance archetype directly grants head-of-finance authority, no separate department dimension). DRF permission classes `IsOwnerOrHOD`, `IsFinance`, `IsHeadOfFinance` (`apps/core/permissions.py`) wrap these for `permission_classes = [...]` use, mirroring Thosmamis's `IsMDorHOD`/`IsAccountant`/`is_head_of_finance()` gate.

- **Source**: Any approval-gated view in Modules 3/4/5/6/8 calling `IsOwnerOrHOD`/`IsFinance`/`IsHeadOfFinance` as a `permission_classes` entry, or calling `user.is_hod(tenant)`/`is_finance(tenant)`/`is_md(tenant)`/`is_head_of_finance(tenant)` directly for finer-grained in-view checks.
- **Used by / read by**: `Membership.role` and `Membership.archetype` for the row matching `(request.user, request.tenant, status='active')` — resolved fresh per request via `User._membership_for(tenant)` / `apps.core.permissions._active_membership(request)`, never cached on the user object.
- **Altered by / written to**: Nothing — this is a read-only check, not a data mutation. Document here anyway because it's a dependency every other module's data flow map should cite rather than re-derive. (`Membership.archetype` itself is written by `TeamMemberView.patch()`, owner/admin only — same endpoint that already manages `role`.)
- **Final destination**: A boolean allow/deny that gates whether a *different* module's write (approve a loan, process a fuel order, advance a clearance file) is allowed to proceed.
- **Tenant isolation check**: Every check is scoped to `Membership.objects.filter(user=..., tenant=request.tenant, status='active')` — a user who's HOD at tenant A gets `None` back (and therefore `False` from every check) when evaluated against tenant B, since no Membership row exists there. Covered by `apps/accounts/tests/test_role_permissions.py::test_role_and_archetype_are_scoped_per_tenant_not_globally` and `::test_permission_classes_deny_when_membership_belongs_to_other_tenant`. Platform admins (`User.is_platform_admin`) bypass all three permission classes, matching the existing bypass in `IsTenantMember`.

## 4. Multi-tenancy considerations

`User` and `Membership` are shared-schema (public) by design — this is correct and matches the login-before-schema-switch requirement. `Branch`, `BranchAuthorization`, and (Phase C) `BranchTransaction` are tenant-scoped (private schema) — decided in Phase B: a new `apps.branches` app, added to `TENANT_APPS` in `freightbase/settings/base.py`. `Department`/`JobCategory` (Phase D) still need their own placement decision when that phase starts.

**`BranchAuthorization`, not a `User.authorized_branches` M2M (deviation from the original plan).** `phases.md` originally called for a `ManyToManyField` on `User`, mirroring Thosmamis. That doesn't port safely: `User` is shared-schema (its table, and any M2M through-table declared on it, lives in the public schema, visible identically from every tenant's connection), while `Branch` is tenant-scoped (a different physical table per tenant schema, same table *name* but different data). A M2M through-table in the public schema would have to store `branch_id` values that only resolve correctly against whichever tenant schema happens to be active on the connection at query time — there's no schema qualifier on the FK to pin it, so the relation is not just unfiltered, it's *meaningless* outside the request that created it. Instead, `BranchAuthorization` lives in `apps.branches` itself: each tenant gets its own physically separate `BranchAuthorization` table (via schema isolation, same as `Branch`), so a row can only ever reference that same tenant's own `Branch` rows — cross-tenant leakage isn't filtered against, it's structurally unrepresentable. `User.can_operate_in_branch()`/`get_accessible_branches()` still exist with the same signatures/behavior the original plan called for.

## 5. Known architectural decisions & trade-offs

- **Driver fields on User vs. separate `fleet.Driver`**: undecided as of this writing — see `rules.md` and Module 4's docs. Affects whether `is_available_for_trip()`-style methods live here or in `fleet`.
- **Role archetypes vs. custom per-tenant roles**: decided — fixed archetypes for launch, see `rules.md` §Tenant-configuration decisions for the reasoning.

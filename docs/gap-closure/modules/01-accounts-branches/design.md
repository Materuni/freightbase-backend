# Module 1: Accounts & Branches — Design

## 1. API surface

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/branches/` | `IsAuthenticated, IsTenantMember` | List / create branches |
| GET/PATCH/DELETE | `/api/v1/branches/<id>/` | `IsAuthenticated, IsTenantMember` (write: `IsMDorHOD`-equivalent) | Branch detail/update/delete |
| GET | `/api/v1/branches/accessible/` | `IsAuthenticated` | Branches the current user can operate in |
| GET | `/api/v1/branches/<id>/transactions/` | `IsAuthenticated, IsTenantMember` | Branch transaction history (supports CSV export via `?format=csv` or a dedicated `/export/` action) |
| POST | `/api/v1/branches/<id>/deposits/` | `IsAuthenticated, IsTenantMember` | Create a Pending deposit transaction |
| POST | `/api/v1/branches/<id>/transfers/` | `IsAuthenticated, IsTenantMember` | Create a Pending transfer transaction (source + destination branch) |
| POST | `/api/v1/branch-transactions/<id>/approve/` | `IsHeadOfFinance` | Approve a pending deposit/transfer — see state machine below |
| POST | `/api/v1/branch-transactions/<id>/reject/` | `IsHeadOfFinance` | Reject with a reason, balance untouched |
| GET | `/api/v1/branches/<id>/daily-balance/` | `IsAuthenticated, IsTenantMember` | Daily balance snapshot/stats |
| GET | `/api/v1/branches/balances-summary/` | `IsAuthenticated, IsTenantMember` | Stored balances across all accessible branches |
| POST | `/api/v1/auth/logout/` | `IsAuthenticated` | Blacklist the refresh token |
| POST | `/api/v1/auth/password-reset/` / `/password-reset/confirm/` | `AllowAny` | Password reset flow |
| GET | `/api/v1/auth/verify-token/` | `IsAuthenticated` | Token validity check |
| POST | `/api/v1/users/<id>/deactivate/` / `/reactivate/` | `IsMDorHOD`-equivalent | User status management — **must** apply last-owner/last-approver protection (see §7) |
| POST | `/api/v1/users/drivers/` | `IsMDorHODorTransportationManager`-equivalent | Driver creation — pending the placement decision in `rules.md` |

## 2. State machines

### BranchTransaction status

```
(created) --(deposit/transfer request)--> Pending
Pending --(approve, requires IsHeadOfFinance)--> Active (current_status=Approved)
Pending --(reject, requires IsHeadOfFinance)--> Canceled (current_status=Rejected)
```

Invalid transitions and their rejection behavior:
- Approve/reject on a transaction not in `Pending`: rejected — "Pending branch transaction not found" (404, since the queryset filters on `status='Pending'`).
- Approve a transfer whose destination branch is missing/inactive: rejected — 400, "Destination branch for this transfer is missing or inactive."
- Approve a transfer that would push the source balance negative: rejected — `InsufficientBalance`, 400.

## 3. Business rules & validation

- **Only `is_head_of_finance()` may approve/reject** — ported directly from Thosmamis's `BranchTransactionApprovalView`, not weakened. This is a single fixed rule, not tenant-configurable (see `rules.md`).
- **Currency resolution** is via a field map (`CURRENCY_BALANCE_FIELD_MAP`), not string matching — supports the accepted currency aliases (e.g. "TZS"/"Tsh" both resolving to the same field) the way Thosmamis's `Branch.get_balance_by_currency()` does, if that alias behavior is confirmed still needed.
- **Balance debit for a transfer must lock the source branch row** (`select_for_update`) before comparing balance — this is the concurrency-safety property, not optional, see the test requirement in `phases.md`.
- **A rejected transaction never touches balance** — only status/description change.

## 4. Role-archetype implementation (Phase A, 2026-08-09)

`Membership` carries two independent fields: `role` (`owner`/`admin`/`staff`/`viewer` — workspace/team/billing management, pre-existing) and the new `archetype` (`none`/`hod`/`finance` — operational approval authority, this phase). They're independent so a person can be e.g. `role='owner'` *and* `archetype='finance'` at once — see the permission matrix's "unless also Head of Finance" note below, which only makes sense if role and archetype can combine.

| Thosmamis concept | Freightbase equivalent |
|---|---|
| `job_title in ('MD', 'Managing Director')` | `Membership.role == 'owner'` (`User.is_md(tenant)`) |
| `job_title in ('HOD', 'Head of Department')` | `Membership.archetype == 'hod'` (`User.is_hod(tenant)`) |
| `job_title in ('ACCOUNTS', 'CASHIER')` | `Membership.archetype == 'finance'` (`User.is_finance(tenant)`) |
| HOD **of the Finance department** (`is_hod()` AND `department.code in ('FIN','FINANCE')`) | `Membership.archetype == 'finance'` (`User.is_head_of_finance(tenant)`) — launch scope collapses the two-dimensional job_title × department check into one archetype value; see `rules.md`'s fixed-archetype decision. Not weakened: Owner/Admin do not get this for free. |
| `core.permissions.IsMDorHOD` | `apps.core.permissions.IsOwnerOrHOD` — also includes `role == 'admin'`, since Freightbase already treats owner/admin as one management tier elsewhere (`TeamView._is_admin`) |
| `core.permissions.IsAccountant` | `apps.core.permissions.IsFinance` |
| (inline `is_head_of_finance()` check in `BranchTransactionApprovalView`) | `apps.core.permissions.IsHeadOfFinance` — kept as its own class, not an alias of `IsFinance`, so this specific non-configurable rule can diverge later without touching every other finance-gated view |

All four `User` methods (`is_md`, `is_hod`, `is_finance`, `is_head_of_finance`) take an explicit `tenant` argument and resolve a fresh `Membership.objects.filter(user=self, tenant=tenant, status='active')` lookup — no caching, no global "is this user an HOD anywhere" shortcut, per the tenant-isolation requirement in `architecture.md` §3. `archetype` is settable via the existing `TeamMemberView.patch()` (owner/admin only), the same endpoint that manages `role`.

## 5. Permission matrix

| Action | Owner/Admin | Head of Finance | Regular staff | Other tenant |
|---|---|---|---|---|
| Create deposit/transfer request | ✅ | ✅ | ✅ (if authorized on the branch) | ❌ |
| Approve/reject transaction | ❌ (unless also Head of Finance) | ✅ | ❌ | ❌ |
| View branch balances | ✅ | ✅ | ✅ (if authorized on the branch) | ❌ |
| Manage branches (create/edit/delete) | ✅ (per role-archetype decision) | — | ❌ | ❌ |

## 5a. Branch implementation (Phase B, 2026-08-09)

- App placement: `apps.branches` (new `TENANT_APPS` entry) — see `architecture.md` §4.
- `Branch.CURRENCY_BALANCE_FIELD_MAP` includes the Thosmamis aliases (`Tsh`→`balance_tzs`, `Dollar`→`balance_usd`, `Kwacha`→`balance_kwacha`) alongside the canonical `TZS`/`USD`/`ZMW` codes — currency set confirmed with the business 2026-08-09 to match Thosmamis exactly, aliases included.
- `Branch.update_balance()` is a plain read-then-write on an already-fetched instance — it does **not** lock the row itself. Callers (the Phase C approval view) are responsible for `select_for_update()` before calling it. Documented as a docstring warning on the method itself so this isn't accidentally called from an unlocked path later.
- `BranchViewSet` (`ModelViewSet` + router, matching the existing `apps.cash` pattern): read gated by `IsTenantMember`, write (create/update/partial_update/destroy) gated by `IsOwnerOrHOD` via `get_permissions()` override. Balance fields are `read_only` on the serializer — the only legitimate way to change a balance is an approved deposit/transfer (Phase C), never a direct `PATCH /branches/<id>/`.
- `GET /api/v1/branches/accessible/` implemented as a `@action(detail=False)` on `BranchViewSet` rather than a separate view class — same router, same base permission (`IsTenantMember`; any authenticated tenant member can ask "what can I see", the response itself is what's scoped).

## 5b. BranchTransaction / approval implementation (Phase C, 2026-08-09)

- `BranchTransaction` gained a `destination_branch` FK not in the original literal field list (`type/currency/amount/balance_before/after/status/current_status/previous_status/description`) — required to represent "Approve a transfer whose destination branch is missing/inactive" from this doc's own edge-case list; a plain FK, not Thosmamis's generic `content_type`/`object_id` relation, since the only ever-referenced model is `Branch`.
- `BranchTransactionViewSet` is read/approve/reject only — `POST /branches/<id>/deposits/` and `/transfers/` (on `BranchViewSet`, not this resource) are the only creation paths, matching the API surface table above.
- **Who may create a deposit/transfer request** (as opposed to approve one) follows this doc's own permission matrix below (Owner/Admin, Head of Finance, or staff authorized on the specific branch) — this is *broader* than Thosmamis's `_is_branch_finance_user` check (finance-ish job titles only; a plain authorized staff member cannot create a request in Thosmamis). Treated as an intentional, already-written design decision (creation is low-risk — nothing moves until a separate Finance-HOD approval — so opening it up to any authorized staff member is a defensible product choice) rather than silently narrowing back to Thosmamis's stricter rule; see `memory.md` for the full reasoning.
- **Approval locks both branches on a transfer, not just the source** (`select_for_update()` on source and destination together, fixed ascending-id order to avoid deadlock) — a correctness improvement over Thosmamis's own approval view, which only locks the source and writes the destination's balance via a plain read-then-write. See `architecture.md`'s transfer data flow map for the full reasoning and the tests that prove it.
- `GET /branches/<id>/daily-balance/` is computed from `BranchTransaction.balance_after` snapshots grouped by day, not a separately-persisted `BranchDailyBalance` model — every number it needs already exists on the transaction rows created by the approval flow above; a second persisted snapshot table would just be a second place for the same number to drift.
- CSV export (`?format=csv`) is a query-param branch on the existing `transactions` action, not a separate `/export/` endpoint — one fewer URL to keep in sync with the JSON version.

## 6. Edge cases & error handling

- Two concurrent approvals of the same Pending transaction: the `status='Pending'` filter in the approval queryset + row locking must ensure only one succeeds; the second should get a clean 404 ("not found" because it's no longer Pending), not a corrupted double-debit.
- A transfer's destination branch is soft-deleted/deactivated between request creation and approval: reject at approval time, not just at creation time (the destination could change state in between).
- Currency mismatch between the transaction and either branch's supported currency list (once currency configurability lands, per `rules.md`): reject explicitly rather than silently defaulting to zero.

## 7. Reused patterns

- **Last-owner/last-approver protection**: `TeamMemberView.patch()` already implements "can't demote/suspend the only active owner." Apply the same pattern when building `UserDeactivateView` — don't let the last Head-of-Finance-equivalent be deactivated if that would leave branch-transaction approval with zero eligible approvers.
- **Seat-limit enforcement pattern** (`billing.services.can_add_seat`) is a model for how any future "does this action fit within the plan's limits" check should be structured — factor out a service function, don't inline the check in the view.

## 8. Phase D implementation (2026-08-09)

- **No separate `UserDeactivateView`/`UserReactivateView`.** Freightbase already has `TeamMemberView.patch()` managing `Membership.status` (active/suspended) with last-owner protection — in a multi-tenant system, "deactivate a user" can only sensibly mean "suspend their membership in *this* tenant" (a global `User.is_active=False`, Thosmamis's actual approach, would deactivate someone across every tenant they belong to, which is wrong here). Phase D extends that existing endpoint's guard rather than building a parallel one.
- **Last-approver protection covers the Finance archetype specifically, not HOD too — a deliberate, narrower scope than "every archetype."** Module 8's cash-request approval (`can_approve_at_level`) always lets an Owner substitute for any missing approver, so losing the last HOD-archetype member there is never a hard block. Module 1's own branch-transaction approval (`IsHeadOfFinance`) has **no** such Owner bypass — the Finance archetype is the only way to approve a branch transaction at all, so it's the one case where losing the last holder is a genuine dead end. Protecting HOD the same way would be defending against a scenario that can't actually happen.
- **Bulk update applies the owner/finance guard against the *batch's* net effect, not per-member sequentially** — checking member-by-member against a queryset that earlier members in the same loop have already mutated would let "step 1 demotes the only owner, step 2 promotes someone else" slip through a check that's individually correct at each step but wrong overall.
- **`AUTH_PASSWORD_VALIDATORS` was unset project-wide before this phase** (Django defaults it to `[]`) — found while wiring `ChangePasswordView`/`PasswordResetConfirmView`, both of which call `validate_password()` expecting it to actually do something. Added Django's standard four validators; this was a genuine pre-existing gap this phase happened to surface, not scope creep — leaving it unset would have made both new endpoints' "rejects weak password" behavior false.

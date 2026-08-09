# Module 8: Cash Management — Architecture

## 1. System context

`apps.cash` is a tenant-scoped app (correct placement already — unlike Module 1's Branch placement question, this one isn't ambiguous: cash requests are unambiguously per-tenant data). Its central model, `CashRequest`, is the funding chokepoint other modules route expenses through rather than a peer domain model.

| Relationship | Module | Nature |
|---|---|---|
| Depends on | Module 1 (Branch model + ledger) | Cannot validate/debit a balance that doesn't exist — hard blocker for Phase 0 |
| Depends on | Module 1 (role-permission layer) | Payment-method role rule, approval-level approver roles |
| Blocked by → blocks | Module 3 (Operations/Clearance) | Clearance-file expenses become CashRequests |
| Blocked by → blocks | Module 4 (Fleet/Transportation) | `TransportationExpense` pays via a linked CashRequest rather than its own logic |
| Feeds | Module 12 (Reports & Analytics) | Classification flags + stats endpoint feed dashboards |

## 2. Data model

| Model | Key fields | FKs to other apps |
|---|---|---|
| `CashRequest` | amount_requested, amount_approved, amount_paid, payment_status, approval_status, `branch` *(new)*, `vehicle` *(new)*, is_office_request/is_file_request/is_transportation_request/is_iou_request *(new flags)*, content_type/object_id generic link *(new)* | `Branch` (Module 1), `trip` (Module 4), `clearance_file` (Module 3), `service_provider` |
| `CashSystemConfiguration` *(new)* | approval_levels, first/second-level approver role + max amount, payment_processor_role, default_currency — tenant-scoped singleton | references Module 1 role archetypes |
| `RequestApproval` *(new)* | request FK, level, approver, status, notes, timestamp | `CashRequest`, `User` |
| `ContainerDepositStatusHistory` *(new)* | deposit FK, from_status, to_status, changed_by, timestamp | `ContainerDeposit` |
| `DepositRollOver` *(new)* | deposit FK, rolled_to (new deposit or period), reason | `ContainerDeposit` |

## 3. Data flow maps

### Cash request payment — validate, debit, mark paid

- **Source**: `POST /api/v1/cash-requests/<id>/pay/` (MD or authorized payment processor submits payment)
- **Used by / read by**: `CashSystemConfiguration` (payment_processor_role check — MD can only pay bank-preferred requests); `Branch.balance_<currency>` (re-read immediately before debiting, inside a locked transaction, mirroring Thosmamis's explicit race-condition guard against stale UI validation)
- **Altered by / written to**: 1. `Branch.balance_<currency>` decremented by (payment amount + transaction charges), inside `select_for_update` on the branch row (same lock pattern as Module 1's transfer approval). 2. A `BranchTransaction` (debit) record created with before/after snapshot, linked back to this `CashRequest`. 3. `CashRequest.amount_paid` incremented, `payment_status` recalculated. 4. On insufficient balance: nothing is written except a structured error response (`error_code`, `available_amount`, `max_payable_amount`) — no partial debit ever.
- **Final destination**: Updated `Branch` balance is visible immediately to any other pending cash request, deposit, or transfer against that branch (shared resource — this is why the lock matters). `CashRequest.payment_status` feeds Module 3/4's expense-linked status displays and Module 12's cash-flow dashboards.
- **Tenant isolation check**: `Branch` and `CashRequest` must both resolve to the requesting user's tenant; a payment request must not be able to reference a branch or cash request belonging to a different tenant even by guessing an ID.

### Multi-level approval — request an approval action at a given level

- **Source**: `POST /api/v1/cash-requests/<id>/approve/` (approver acts on their level)
- **Used by / read by**: `CashSystemConfiguration` (how many levels this tenant requires, which role/max-amount applies to each level); existing `RequestApproval` records for this request (to determine which level is next and whether this approver is eligible for it)
- **Altered by / written to**: A new `RequestApproval` row (level, approver, status=approved, timestamp). If this was the final required level, `CashRequest.approval_status` → `'approved'`; if not, it stays pending at the next level. Rejection at any level sets `CashRequest.approval_status` → `'rejected'` and does not create further approval rows.
- **Final destination**: `CashRequest.approval_status` gates whether the payment flow (above) can be invoked at all — payment must not be reachable on a request that hasn't cleared every configured approval level.
- **Tenant isolation check**: `CashSystemConfiguration` lookup must resolve to the requesting tenant's own config row, never a default/global fallback that silently applies the wrong thresholds.

## 4. Multi-tenancy considerations

`apps.cash` staying a tenant-scoped app is correct and requires no placement decision (unlike Module 1's Branch). The one genuine tenant-scoping risk is `CashSystemConfiguration`: it must be a true per-tenant singleton (one row per tenant schema, or explicitly tenant-FK'd if implemented as a shared-schema table), seeded with sane defaults at tenant provisioning time — not a global settings object that happens to work for the first tenant tested against.

## 5. Known architectural decisions & trade-offs

- **Approval-level roles reference Module 1's role-archetype system** once that exists, rather than Thosmamis's free-text role string — decided, see `rules.md`.
- **Debit-then-record vs. record-then-debit ordering**: follow Thosmamis's re-validate-immediately-before-debit pattern exactly (re-read balance inside the lock, not the value cached from an earlier request-detail view) — this is the specific mechanism that closes the race condition, not incidental ordering.

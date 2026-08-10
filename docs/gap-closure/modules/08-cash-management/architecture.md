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
| `CashRequest` | amount_requested, amount_approved, amount_paid, payment_status, approval_status, `required_approval_levels` *(Phase A snapshot)*, `branch` *(Phase 0)*, `vehicle` *(Phase 0)*, is_office_request/is_file_request/is_transportation_request/is_iou_request *(Phase 0 flags)* | `Branch` (Module 1), `trip` (Module 4), `clearance_file` (Module 3), `service_provider`; referenced *from* `BranchTransaction.source` (Module 1's generic link), not the other way — `CashRequest` itself carries no generic FK |
| `CashSystemConfiguration` *(Phase A)* | approval_levels (1 or 2), first/second-level approver role (genuinely enforced against Module 1's role/archetype vocabulary — see `memory.md`'s 2026-08-09 finding: Thosmamis's equivalent fields are stored but never actually checked) + max amount per level, default_currency — tenant-scoped singleton. No `payment_processor_role` — Phase 0 already fixed that rule with the business, and Thosmamis's own field was equally decorative. | references Module 1 role archetypes |
| `RequestApproval` *(Phase A)* | cash_request FK, level, approver, status, approved_amount, notes, timestamp | `CashRequest`, `User` |
| `ContainerDepositStatusHistory` *(Phase C)* | container_deposit FK, from_status, to_status, changed_by, notes, timestamp — written only by `ContainerDeposit.set_status()` (see §3's rollover data flow for why `deposit_status` isn't directly writable anymore) | `ContainerDeposit` |
| `DepositRollOver` *(Phase C)* | container_deposit FK, `clearance_file` FK, reason, created_by — matches Thosmamis's actual working model exactly (corrected from this doc's original looser "rolled_to (new deposit or period)" description, which didn't match the real reference implementation) | `ContainerDeposit`, `operations.ClearanceFile` |

## 3. Data flow maps

### Cash request payment — validate, debit, mark paid

**Correction, 2026-08-09 (Phase 0 re-verification pass):** this data flow map originally claimed Thosmamis debits the branch "inside a locked transaction... same lock pattern as Module 1's transfer approval." That's wrong — read directly against the live code (`apps/accounts/mixins.py::_create_payment_transaction` and `create_branch_transaction`, called from `CashRequest.process_payment`), Thosmamis's actual payment path has **no `select_for_update()` anywhere**. It re-checks the balance immediately before writing (closing the *stale-read-from-an-earlier-request-detail-view* race the code comments describe), and wraps the debit in `db_transaction.atomic()` — but `atomic()` alone only gives all-or-nothing rollback-on-exception, not row-level serialization against a concurrent reader. Two payments hitting the same branch at the same instant could both read the same pre-debit balance, both pass the sufficiency check, and both write — the exact lost-update shape Module 1 Phase C's transfer-approval fix (see Module 1's `architecture.md`) closed for branch-to-branch transfers, present here unfixed in the system being ported from. Not filed as a follow-up — fixed directly in the Freightbase implementation below, per `design.md` §6's existing instruction to reuse Module 1's (already-locked) debit helper rather than reimplementing the balance write here.

**Also corrected:** `CashRequest.branch` in Thosmamis is not a pre-assigned "which branch does this request draw from" field — its own docstring is explicit: "Branch where payment was processed (set by cashier)," null until payment, and set to `processed_by_user.get_primary_branch()` — literally `self.authorized_branches.filter(status='Active').first()`, i.e. whichever authorized branch happens to sort first, not a deliberate choice by the payer. Freightbase requires the payer to specify the branch explicitly on the payment request instead (validated via `user.can_operate_in_branch(branch)`) — see `design.md` §3 for why "silently pick the payer's first authorized branch" isn't safe to port as-is for a user who might manage more than one.

- **Source**: `POST /api/v1/cash-requests/<id>/pay/` (payment-processor-eligible user submits payment, naming the branch explicitly)
- **Used by / read by**: Role check via Module 1's `is_finance(tenant)`/`is_md(tenant)` (`can_process_payments`-equivalent — see `design.md` §3 for the exact MD/bank-preferred rule); `user.can_operate_in_branch(branch)` (the named branch must be one the payer is actually authorized on); `Branch.balance_<currency>` re-read *inside* the lock acquired for the debit, not a value cached from an earlier response
- **Altered by / written to**: 1. `Branch` row `select_for_update()`-locked, then `Branch.balance_<currency>` decremented by (payment amount + transaction charges) via the same `Branch.update_balance()` helper Module 1's transfer/deposit approval already uses — real row-level serialization, not just atomicity. 2. A `BranchTransaction` (type to be decided — see `design.md` §3, Thosmamis uses `'expense'`) record created with before/after snapshot, linked back to this `CashRequest`. 3. `CashRequest.branch` set to the paying branch, `amount_paid` incremented, `payment_status` recalculated. 4. On insufficient balance: nothing is written except a structured error response (`error_code`, `available_amount`, `max_payable_amount`) — no partial debit ever, verified against the *locked* read.
- **Final destination**: Updated `Branch` balance is visible immediately to any other pending cash request, deposit, or transfer against that branch (shared resource — this is why the lock matters). `CashRequest.payment_status` feeds Module 3/4's expense-linked status displays and Module 12's cash-flow dashboards.
- **Tenant isolation check**: `Branch` and `CashRequest` must both resolve to the requesting user's tenant — automatic for `Branch` via schema isolation (see Module 1's `architecture.md` §4); `CashRequest` is itself tenant-scoped the same way, since `apps.cash` is already a `TENANT_APPS` entry.

### Multi-level approval — request an approval action at a given level

**Implemented 2026-08-09 (Phase A).**

- **Source**: `POST /api/v1/cash-requests/<id>/approve/` or `/reject/` (approver acts on `CashRequest.next_required_level()`, not a level named in the request — the server determines what's next, closing off a client naming an arbitrary level)
- **Used by / read by**: `CashSystemConfiguration.get_or_create_default()` (which role is configured for that level); `can_approve_at_level()` (`apps/cash/permissions.py`) checks the acting user's `Membership.role`/`archetype` against it, Owner always eligible; `CashRequest.required_approval_levels` (the creation-time snapshot, not the live config) plus existing `RequestApproval` rows determine which level is next
- **Altered by / written to**: A new `RequestApproval` row, created (not later mutated) at decision time with `status='approved'`/`'rejected'` already set. If this was the final required level, `CashRequest.approval_status` → `'approved'`, `amount_approved` set. If not, only the `RequestApproval` row is written — `CashRequest.approval_status` stays `'pending'`. Rejection at any level sets `CashRequest.approval_status` → `'rejected'` immediately and no further level can act (`next_required_level()` returns `None` once status isn't `'pending'`).
- **Final destination**: `CashRequest.approval_status` gates whether `process_payment()` (Phase 0) can be invoked at all — verified by `apps/cash/tests/test_approval.py::test_payment_unreachable_until_all_levels_cleared`.
- **Tenant isolation check**: Automatic via schema isolation — `apps.cash` is a `TENANT_APPS` entry, so `CashSystemConfiguration.objects`/`CashRequest.objects` only ever see the current tenant schema's own rows; there's no cross-tenant config row to accidentally read.

### Container deposit rollover — apply a deposit toward a different clearance file

**Implemented 2026-08-09 (Phase C).**

- **Source**: `POST /api/v1/container-deposits/<id>/rollover/` (`ContainerDepositViewSet.rollover`), naming the target `clearance_file`
- **Used by / read by**: `ContainerDeposit.roll_over()` reads the deposit's current `deposit_status` (to record it as `from_status`)
- **Altered by / written to**: 1. A `ContainerDepositStatusHistory` row (`from_status`=previous, `to_status='rolled_over'`) — via `set_status()`, the single choke point every status change goes through (see §2's note: `deposit_status` is no longer directly writable via `PATCH`, closing a gap where a direct edit could change status with no audit row at all — `apps/cash/tests/test_deposit.py::test_direct_patch_cannot_change_deposit_status` proves this). 2. `ContainerDeposit.deposit_status` → `'rolled_over'`. 3. A `DepositRollOver` row linking the deposit to `clearance_file`.
- **Final destination**: `DepositRollOver` records are how a clearance file's true cost basis includes deposits paid under a different, earlier file — read by whatever billing/reporting eventually reconciles a clearance file's full cost (not yet built elsewhere in this codebase).
- **Tenant isolation check**: Automatic via schema isolation — both `ContainerDeposit` and `operations.ClearanceFile` are tenant-scoped apps, so a `clearance_file` ID from another tenant simply won't resolve in the current schema (`Filter(pk=...).first()` returns `None` → 404, not a silent cross-tenant link).

### Bulk payment — pay a set of approved requests from one branch, atomically

**Implemented 2026-08-09 (Phase B).**

- **Source**: `POST /api/v1/cash-requests/bulk-pay/` (naming the branch and a list of `cash_requests` explicitly, same as single payment)
- **Used by / read by**: `can_process_payment()` checked once per request (an Owner is only eligible if *every* request in the batch is bank-preferred, matching Thosmamis's real `can_process_bulk_payments` rule); `user.can_operate_in_branch(branch)` once for the batch
- **Altered by / written to**: One outer `transaction.atomic()` wraps: 1. `BulkPaymentBatch` row created. 2. `CashRequest.process_payment()` called once per request — each one locks the branch, re-validates, debits its own principal, creates its own `expense`/`external_payment` `BranchTransaction` (the fix for Thosmamis's missing-principal-debit bug — see `memory.md`). 3. `CashRequest.bulk_payment_batch` set on each. 4. If `total_charges > 0`, one more locked debit + one `BranchTransaction` linked to the *batch* (not any individual request) via `source`. Any exception at any step (including a later request in the loop failing its own balance check) unwinds the *entire* outer transaction — nothing from earlier in the loop survives either, which is what makes this genuinely all-or-nothing rather than "mostly."
- **Final destination**: Same as single payment — branch balance feeds every other pending request/deposit/transfer against it; `BulkPaymentBatch` is the audit unit `cancel()` operates on.
- **Tenant isolation check**: Automatic via schema isolation, same as single payment — a `cash_requests` ID from another tenant simply isn't in `CashRequest.objects` for the current schema, so `BulkPaymentSerializer`'s `PrimaryKeyRelatedField` rejects it at validation time, before any branch is even touched.

### Payment cancellation (single or bulk) — reverse a debit

**Implemented 2026-08-09 (Phase B).**

- **Source**: `POST /api/v1/cash-requests/<id>/cancel/` (single) or `POST /api/v1/bulk-payment-batches/<id>/cancel/` (bulk, which calls the same single-request reversal once per request in the batch)
- **Used by / read by**: `BranchTransaction` rows matching `source=this CashRequest, transaction_type in (expense, external_payment), is_reversal=False, reversed_by=None` — the `reversed_by` guard (new this phase) is what stops a second cancel attempt from double-crediting the branch
- **Altered by / written to**: Per original transaction being reversed: 1. If `expense`, the branch is locked and credited back the exact original amount. 2. A new `reversal`-type `BranchTransaction` is created. 3. The original's `reversed_by` is set, marking it consumed. 4. `CashRequest.amount_paid`/`transaction_charges` reset to 0, `payment_status` → `'not_paid'`.
- **Final destination**: Same branch balance, now restored — visible immediately to the next pending payment/deposit/transfer against it.
- **Tenant isolation check**: Automatic via schema isolation — same as every other operation in this module.

## 4. Multi-tenancy considerations

`apps.cash` staying a tenant-scoped app is correct and requires no placement decision (unlike Module 1's Branch). The one genuine tenant-scoping risk is `CashSystemConfiguration`: it must be a true per-tenant singleton (one row per tenant schema, or explicitly tenant-FK'd if implemented as a shared-schema table), seeded with sane defaults at tenant provisioning time — not a global settings object that happens to work for the first tenant tested against.

## 5. Known architectural decisions & trade-offs

- **Approval-level roles reference Module 1's role-archetype system** once that exists, rather than Thosmamis's free-text role string — decided, see `rules.md`.
- **Debit-then-record vs. record-then-debit ordering**: follow Thosmamis's re-validate-immediately-before-debit pattern exactly (re-read balance inside the lock, not the value cached from an earlier request-detail view) — this is the specific mechanism that closes the race condition, not incidental ordering.

# Module 5: Finance (Payroll / HR-Finance) — Design

## 1. API surface (Phase A)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/salaries/` | `IsTenantMember` | List/create salary records |
| GET/PATCH | `/api/v1/salaries/{id}/` | `IsTenantMember` | Retrieve/update a draft salary |
| POST | `/api/v1/salaries/{id}/approve/` | `IsOwnerOrHOD` | Approve a pending salary for payment. Rejects if already approved/rejected. |
| POST | `/api/v1/salaries/{id}/reject/` | `IsOwnerOrHOD` | Reject a pending salary. Rejects if already paid. |
| POST | `/api/v1/salaries/bulk-approve/` | `IsOwnerOrHOD` | Body: `{"salary_ids": [...], "notes": "..."}`. Approves every `pending` salary in the list, silently skips ids that aren't pending (matches Thosmamis's own `SalaryBulkApproveView` behavior — it filters `approval_status='Pending'` rather than erroring on a non-pending id). |
| POST | `/api/v1/salaries/{id}/pay/` | `IsFinance` | Body: `{"branch": "<uuid>", "payment_method": "bank", "transaction_charges": "0", "reference_number": "...", "notes": "..."}`. Rejects: not approved (400), already paid (400), insufficient branch balance for cash/mobile methods (400 with available/required amounts). |
| POST | `/api/v1/salaries/bulk-pay/` | `IsFinance` | Body: `{"salary_ids": [...], "branch": "<uuid>", "payment_method": "bank", "total_charges": "0", ...}`. All-or-nothing — one atomic block, matches `BulkPaymentBatch.pay()`. |
| POST | `/api/v1/salaries/{id}/cancel-payment/` | `IsFinance` | Reverses a single salary's payment + branch credit. Rejects if not paid. |
| POST | `/api/v1/salary-bulk-payment-batches/{id}/cancel/` | `IsFinance` | Reverses every salary in the batch + shared charges. Rejects if already cancelled or nothing paid in the batch. |
| GET | `/api/v1/invoice-line-items/` (+ CRUD) | `IsTenantMember` | Line items for an invoice; create/update/delete recompute the parent invoice's totals |
| POST | `/api/v1/invoices/{id}/send/` | `IsOwnerOrHOD` | DRAFT → SENT. No-op (200, unchanged) if already sent — matches Thosmamis's `mark_as_sent()`, which only acts from DRAFT. |
| POST | `/api/v1/invoices/{id}/cancel/` | `IsOwnerOrHOD` | Any non-CANCELLED status → CANCELLED. Body: `{"reason": "..."}`. |
| POST | `/api/v1/invoices/{id}/record-payment/` | `IsFinance` | Existing action, now backed by `Invoice.record_payment()` instead of inline view logic. Rejects: non-positive amount (400). |

## 2. State machines

### Salary — `approval_status`
```
pending --(approve, IsOwnerOrHOD)--> approved
pending --(reject, IsOwnerOrHOD)--> rejected
```
Invalid transitions:
- `approved`/`rejected` → `approved` via approve: rejected, 400 ("already approved"/"rejected salaries cannot be approved — create a new record")
- anything → `rejected` via reject, when `payment_status='paid'`: rejected, 400 ("cannot reject a paid salary") — matches Thosmamis's own guard exactly

### Salary — `payment_status`
```
not_paid --(pay, IsFinance, requires approval_status='approved')--> paid
paid --(cancel-payment, IsFinance)--> not_paid
```
Invalid transitions:
- `not_paid` → `paid` via pay, when `approval_status != 'approved'`: rejected, 400 ("salary must be approved before payment")
- `paid` → `paid` via pay: rejected, 400 ("salary has already been paid")
- `not_paid` → `not_paid` via cancel-payment: rejected, 400 ("salary is not paid")

### Invoice — `invoice_status`
```
draft --(send, IsOwnerOrHOD)--> sent
sent/partially_paid --(record-payment, IsFinance)--> partially_paid | paid   [derived by update_status_from_payments(), not chosen by the caller]
draft/sent/partially_paid/overdue --(cancel, IsOwnerOrHOD)--> cancelled
```
Invalid transitions:
- `cancelled` → anything: `cancel()`/`mark_as_sent()` are no-ops on an already-cancelled/already-sent invoice (idempotent, not an error) — matches Thosmamis's own `if self.invoice_status != 'CANCELLED':` / `if self.invoice_status == 'DRAFT':` guards exactly, which silently no-op rather than 400 on a repeat call.
- payment recorded against a `cancelled` invoice: **not blocked at the model layer in Thosmamis** (confirmed by reading `InvoicePayment.save()` — it unconditionally calls `invoice.update_status_from_payments()`, which itself has an explicit `if self.invoice_status == 'CANCELLED': return` early-out, so the payment row is created but the invoice status is left CANCELLED, not flipped to PARTIALLY_PAID). Freightbase's `Invoice.record_payment()` ported this exact behavior — it's a deliberate no-op guard in the recompute step, not a validation gap; the view layer additionally rejects the whole action with 400 for a cancelled invoice, which is strictly safer than Thosmamis's own (silent-but-harmless) behavior.

## 3. Business rules & validation

- **`total_amount` is never user-settable directly** — always `max(base_salary - deductions + bonuses, 0)`, recomputed in `Salary.save()`. Matches Thosmamis's `Salary.save()`/`calculate_total_amount()` (`salary.py:202-206,372-374`).
- **Phase A `deductions` is a plain input field**, not auto-calculated — see `rules.md`'s scoping note. Do not wire `calculate_deductions()` logic in this phase.
- **`Salary.process_payment()` requires an explicit `branch` argument**, not a `get_primary_branch()` lookup (Thosmamis's `process_payment()` calls `processed_by_user.get_primary_branch()`, `salary.py:406` — Freightbase's `User` model has no equivalent method; the caller supplies which branch is paying, matching `VehicleFine.process_payment(*, processed_by, branch, ...)`'s established signature in this codebase).
- **Cash/mobile payment methods require sufficient branch balance; bank/cheque do not** — ported directly from Thosmamis's `process_payment()` (`salary.py:417-423`, `if payment_method in ('CASH', 'MOBILE') and not cashier_branch.has_sufficient_balance(...)`) — a real, deliberate distinction (a bank transfer isn't drawn from the branch's till balance), not an oversight to "fix" into a blanket check.
- **`transaction_charges` is added to the branch debit, not to the salary's `total_amount`** — `get_total_payment_amount() = total_amount + transaction_charges`, matches `salary.py:376-380` exactly. Cash payment method zeroes `transaction_charges` regardless of what was passed (`salary.py:411-412`) — ported as-is.
- **Invoice numbers are concurrency-safe** (see `architecture.md` §2) — a deliberate improvement over Thosmamis's own racy `generate_invoice_number()`.
- **`InvoiceLineItem.save()` recomputes the parent invoice's `subtotal`/`total_amount`/`outstanding_amount` from every active line item, every save** — not additive. Two saves of the same line item (e.g. an edit) must not double-count; confirmed safe because the recompute sums the current DB state of all active `line_items`, not "add this delta."
- **`mark_amended()` only flags amendment for an invoice that's already been sent** (`if self.sent_date and self.invoice_status != 'CANCELLED':`) — a DRAFT invoice being edited isn't an "amendment," it just hasn't been shared with the client yet. Matches `invoice.py:309-318` exactly.

## 4. Permission matrix

| Action | Owner/Admin/HOD | Finance | Other member | Anonymous/other tenant |
|---|---|---|---|---|
| View salaries/invoices | ✅ | ✅ | ✅ | ❌ (403/404) |
| Create/edit salary (draft) | ✅ | ✅ | ✅ | ❌ |
| Approve/reject/bulk-approve salary | ✅ | ❌ | ❌ | ❌ |
| Pay/bulk-pay/cancel-payment salary | ❌ | ✅ | ❌ | ❌ |
| Send/cancel invoice | ✅ | ❌ | ❌ | ❌ |
| Record invoice payment | ❌ | ✅ | ❌ | ❌ |
| Create/edit/delete invoice line item | ✅ | ✅ | ✅ | ❌ |

`IsOwnerOrHOD` for salary approve/reject mirrors Thosmamis's `request.user.can_approve_requests()` gate (`salary_views.py:458`) — Freightbase has no per-tenant configurable "approval levels" system (`SystemConfiguration.approval_levels`, `salary_views.py:449-456`) the way Thosmamis's cash-request module does, so the single-tier `IsOwnerOrHOD` gate applies uniformly, matching how Module 8's own cash-request approvals already handle the same simplification.

## 5. Edge cases & error handling

- **Concurrent invoice creation:** `select_for_update()`-then-allocate on the `INV-{year}-` prefix, same retry-on-`IntegrityError` pattern as `ClearanceFile._next_file_number()` — covered by a concurrency test (RULES.md §5).
- **Bulk-pay partial failure:** one atomic block; if any salary in the list fails a guard (not approved, already paid, currency mismatch across the batch), the whole batch rolls back — no salary in the batch ends up paid while others fail. Matches `BulkPaymentBatch.pay()`'s existing all-or-nothing design.
- **Cancelling a bulk batch when some salaries were already individually cancelled out-of-band:** filters to `payment_status='paid'` before reversing (matches `SalaryBulkPaymentBatch.cancel_bulk_payment()`'s `self.salaries.filter(payment_status='Paid')`) — a salary no longer paid is simply skipped, not an error.
- **Deleting a `Branch` referenced by a paid `Salary`:** `Salary.branch` is `SET_NULL` — the payment record survives with `branch=None`, matching every other payment-history field in this codebase (`VehicleFine.branch`, `CashRequest`'s branch references).
- **Invoice line item deleted (soft) after invoice was sent:** recompute still runs (line item's `soft_delete()` excludes it from the active-manager-backed `line_items` reverse relation used for the sum), and `mark_amended()` is called explicitly by the line-item viewset's `perform_destroy` when the parent invoice has already been sent — the client-facing amendment flag Thosmamis's own additional-charge-cancellation flow sets for the same reason.

## 6. Reused patterns

- Real branch debit/credit: `apps.branches.models.Branch.select_for_update()` + `update_balance()` + `BranchTransaction.objects.create(...)`, exactly as `VehicleFine.process_payment()` (Module 4 Phase B) and `CashRequest.process_payment()` (Module 8) already do. Do not reinvent a signal-driven mixin (Thosmamis's `BranchPaymentMixin`) — this program has consistently substituted the explicit version everywhere.
- Bulk-batch all-or-nothing pay/cancel: reuse `apps.cash.models.bulk_payment.BulkPaymentBatch`'s shape and reasoning directly for `SalaryBulkPaymentBatch` — same bug class it already fixed (Thosmamis's own bulk-pay not debiting per-item principal) applies here too.
- Concurrency-safe sequential numbering: `ClearanceFile._next_file_number()`/`CashRequest._next_request_number()`'s `select_for_update` + retry-on-`IntegrityError` pattern, for `Invoice._next_invoice_number()`.
- Role gates: `IsOwnerOrHOD` (approval-tier actions) and `IsFinance` (money-movement actions) from `apps.core.permissions` — do not add a new ad-hoc permission class for either tier.

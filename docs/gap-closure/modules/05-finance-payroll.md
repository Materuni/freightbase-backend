# Module 5: Finance (Payroll / HR-Finance)

**Status:** 🔴 Not started — biggest lift alongside Inventory
**Owner:** _unassigned_
**Thosmamis reference:** `apps/finance/models/{salary.py, loan.py, advance_salary.py, fine.py, deduction_payment.py, invoice.py, salary_bulk_payment.py}`
**Freightbase location:** `apps/finance/models/{payment.py, invoice.py}`

## Current state in Freightbase

Only `payment.py` and `invoice.py` exist (203 lines total). This covers generic payment/invoice recording but none of Thosmamis's payroll/HR-finance subsystem: salary processing, loans, advances, fines, and deductions. This is a full subsystem to build, not an extension of what's there — scope it as its own mini-project (matches the phasing note in the master README).

## Gap list — this is effectively a from-scratch build

| Thosmamis model | What it does | Key fields/logic to preserve |
|---|---|---|
| `Salary` | Monthly salary run per employee | month/year, base_salary, deductions, bonuses, total_amount, currency, payment_status/method, `is_paid`, transaction_charges, approval_status + approved_at/notes |
| `SalaryBulkPaymentBatch` | Batch-pay multiple salaries in one bank transfer | currency, total_charges, payment_method, reference_number — groups individual `Salary` payments |
| `Loan` | Employee loan with multi-stage approval | amount, currency, term_months, start/end date; **4-stage approval chain**: guarantor → HOD → accountant → final/management, each with status/comment/timestamp; payment_status, repayment_status |
| `LoanPayment` | Repayment installment tracking | amount, payment_date, is_paid |
| `AdvanceSalaryRequest` | Salary advance | amount, currency, request_date, description; MD approval (status/comment/timestamp); payment_status/method; `is_deducted` flag (ties into next salary run's deductions) |
| `Fine` | Disciplinary/financial fine on an employee | amount, currency, term_months, start/end date, payment_status, `deduction_status` (ties into salary deductions) |
| `DeductionPayment` | Generic deduction record, linked via `object_id` (likely GenericForeignKey to Loan/Fine/Advance) | amount, payment_date, is_paid, description |
| `Invoice` / `InvoiceLineItem` / `InvoicePayment` | Client-facing invoicing — richer than Freightbase's current `invoice.py` | invoice_number, type, status, GenericForeignKey via `object_id` (likely to ClearanceFile/Trip), date/due_date, currency, subtotal/tax/total/paid/outstanding amounts, amendment tracking; line items with quantity/unit_price, can link 1:1 to a `TripAdditionalCharge`; payment records with method/reference |

## Tenant-configuration decisions

- [ ] **Approval chain length/roles.** Thosmamis's `Loan` model hardcodes a 4-stage chain (guarantor → HOD → accountant → management). This is the single most business-specific piece of logic in the whole finance module. Decide: keep it fixed (matches how Kezmak's client actually approves loans, and probably how most similar businesses do too), or make the number of stages and which role each stage maps to tenant-configurable. Recommend: keep fixed for launch, revisit only if a second tenant's approval process genuinely differs — don't over-engineer configurability before there's a second data point.
- [ ] **Currency list** — same decision as Module 1 (branches): should follow whatever tenant-currency-configuration approach gets decided there, applied consistently here.
- [ ] **Deduction linkage.** Thosmamis uses `object_id` (implies GenericForeignKey) so a `DeductionPayment` can point at a Loan, Fine, or Advance generically. Confirm this pattern (vs. three separate FKs) is worth preserving — GenericForeignKey trades type-safety for flexibility; fine for an internal tool, worth a second look for a system multiple tenants depend on.

## Implementation checklist

**Phase A — Core salary & invoicing (highest business value first)**
- [ ] `Salary` model, migration, serializer, views, admin
- [ ] `SalaryBulkPaymentBatch` model + endpoint to batch-pay a set of salaries
- [ ] Extend existing `Invoice` to match Thosmamis depth: line items, payments, amendment tracking, generic linkage to the source record (ClearanceFile/Trip/etc.)
- [ ] `InvoiceLineItem`, `InvoicePayment` models
- [ ] Tests: salary calculation with deductions/bonuses, bulk payment batch totals, invoice outstanding-amount calculation

**Phase B — Loans, advances, fines**
- [ ] `Loan` model with the 4-stage approval chain (per decision above), `LoanPayment`
- [ ] `AdvanceSalaryRequest` model, with `is_deducted` flag wired to the next salary run
- [ ] `Fine` model with `deduction_status` wired to salary deductions
- [ ] `DeductionPayment` (decide GenericForeignKey vs. explicit FKs per decision above)
- [ ] Tests: full approval chain state machine for loans, advance-to-deduction flow, fine-to-deduction flow

**Phase C — Salary estimate / employee-facing view**
- [ ] Port `User.salary_estimate()`-equivalent: base salary minus active loan/fine/advance deductions, computed on demand
- [ ] Tests for the estimate calculation against a mix of active loans/fines/advances

## Acceptance criteria
- [ ] A full monthly salary run can be processed and bulk-paid, with loan/advance/fine deductions correctly applied
- [ ] The multi-stage loan approval chain matches Thosmamis's behavior exactly (same stages, same gating)
- [ ] Invoices support line items, partial payments, and amendments

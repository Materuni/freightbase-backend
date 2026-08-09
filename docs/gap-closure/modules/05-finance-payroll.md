# Module 5: Finance (Payroll / HR-Finance)

**Status:** 🔴 Not started — biggest lift alongside Inventory
**Owner:** _unassigned_
**Thosmamis reference:** `apps/finance/{models/{salary.py, loan.py, advance_salary.py, fine.py, deduction_payment.py, invoice.py, salary_bulk_payment.py}, views/{salary_views.py, loan_views.py, advance_salary_views.py, fine_views.py, invoice_views.py}, services/invoice_service.py}`
**Freightbase location:** `apps/finance/{models/{payment.py, invoice.py}, views/{payments.py, invoices.py}}`
**Verification:** models + views read directly in both repos — the view layer confirms this is an even larger build than the model count alone suggested

## Current state in Freightbase

Only `payment.py` and `invoice.py` exist (203 lines total), behind a plain `PaymentViewSet` and an `InvoiceViewSet` with two extra actions (`record-payment`, `receivables` summary). This covers generic payment/invoice recording but none of Thosmamis's payroll/HR-finance subsystem: salary processing, loans, advances, fines, and deductions. This is a full subsystem to build, not an extension of what's there — scope it as its own mini-project (matches the phasing note in the master README).

**What reading the actual view files added to the picture:** this isn't just "port the models" — several of Thosmamis's finance workflows are operationally substantial features in their own right:
- **`SalaryBulkExportTxtView`** generates a bank-upload-format text file for a batch salary payment — this is an integration point with a specific bank's bulk-payment file format, not a generic export. Confirm which bank format(s) are actually needed before building, since this can't be inferred from the model alone.
- **Projected end-of-month payroll** (`ProjectedEndOfMonthView` + `ProjectedEndOfMonthPreviewView` + `GenerateSalariesFromProjectedView`) — a preview-then-commit pattern for generating a month's salary batch from current employee data before it's finalized, distinct from processing an already-created `Salary` row.
- **Salary has its own multi-step lifecycle**, not just a paid/unpaid flag: `SalaryApproveView`/`SalaryRejectView`/`SalaryBulkApproveView` (approval), then `SalaryPaymentView`/`SalaryBulkPaymentView` (payment), then `SalaryCancelPaymentView`/`SalaryBulkPaymentCancelView` (reversal) — a full state machine, not a boolean.
- **Loan approval has a guarantor-specific view** (`GuarantorLoansView`, `MyLoansView`) alongside the HOD/accountant/management stages already known from the model — meaning the loan approval chain isn't just permission-gated by role, it's scoped to *which specific person* was named guarantor on *that* loan, which is a materially different (per-instance) authorization model than the role-based gates used elsewhere.
- **Invoicing has real reporting depth**: `InvoiceAgingReportView` (receivables aging — 30/60/90-day buckets, standard AR reporting) and `InvoicePreviewView` (render before finalizing) exist beyond basic CRUD.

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
- [ ] **Bank export file format.** `SalaryBulkExportTxtView`'s output format is tied to a specific bank's bulk-payment upload spec. Confirm with the business which bank(s) tenants actually need — don't guess the format, get a sample file from the current process.

## Implementation checklist

**Phase A — Core salary lifecycle & invoicing (highest business value first)**
- [ ] `Salary` model, migration, serializer, views, admin
- [ ] Salary state machine: approve/reject/bulk-approve → pay/bulk-pay → cancel-payment/bulk-cancel (port as a real state machine, not a boolean `is_paid`)
- [ ] Projected end-of-month payroll: preview-then-generate pattern (`ProjectedEndOfMonthPreviewView` → `GenerateSalariesFromProjectedView` equivalents)
- [ ] `SalaryBulkPaymentBatch` model + endpoint to batch-pay a set of salaries + bank-export-file generation (per the format decision above)
- [ ] Extend existing `Invoice` to match Thosmamis depth: line items, payments, amendment tracking, generic linkage to the source record (ClearanceFile/Trip/etc.)
- [ ] `InvoiceLineItem`, `InvoicePayment` models
- [ ] `InvoiceAgingReportView`-equivalent (AR aging buckets) and preview-before-finalize action
- [ ] Tests: salary state-machine transitions, bulk payment batch totals + export file correctness, invoice outstanding-amount calculation, aging report bucket correctness

**Phase B — Loans, advances, fines**
- [ ] `Loan` model with the 4-stage approval chain (per decision above), `LoanPayment`
- [ ] **Per-instance guarantor authorization**: the guarantor stage isn't role-based like the others — it's scoped to whichever specific person was named guarantor on that loan (`GuarantorLoansView`/`MyLoansView` pattern). Design this as an explicit FK-based check (`loan.guarantor == request.user`), not a role permission class — it's a different authorization shape than every other approval gate in this codebase and worth calling out so it isn't implemented wrong by analogy to the role-based ones
- [ ] `AdvanceSalaryRequest` model, with `is_deducted` flag wired to the next salary run
- [ ] `Fine` model with `deduction_status` wired to salary deductions
- [ ] `DeductionPayment` (decide GenericForeignKey vs. explicit FKs per decision above)
- [ ] Tests: full approval chain state machine for loans (including guarantor-specific authorization), advance-to-deduction flow, fine-to-deduction flow

**Phase C — Salary estimate / employee-facing view**
- [ ] Port `User.salary_estimate()`-equivalent: base salary minus active loan/fine/advance deductions, computed on demand
- [ ] `MyLoansView`/`MySalariesView`-equivalent self-service views (an employee viewing their own records, not just admin/HOD views)
- [ ] Tests for the estimate calculation against a mix of active loans/fines/advances

## Acceptance criteria
- [ ] A full monthly salary run can be previewed, generated, approved, bulk-paid (with a correct bank export file), and reversed if needed, with loan/advance/fine deductions correctly applied
- [ ] The multi-stage loan approval chain matches Thosmamis's behavior exactly, including the guarantor stage being scoped to the specific named guarantor, not any HOD
- [ ] Invoices support line items, partial payments, amendments, and an AR aging report

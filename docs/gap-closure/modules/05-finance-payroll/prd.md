# Module 5: Finance (Payroll / HR-Finance) — PRD

**Status:** 🟢 Feature-complete for documented scope — Phases A–D done (2026-08-20)
**Last verified against live code:** 2026-08-20 — Phase D implemented and tested (`test_payroll_profile.py`, `test_projected_eom.py`). Leave requests, invoice aging, and Client 360 payroll widgets remain out of this module's documented scope.

## 1. Why this module matters

This is the biggest net-new build in the whole gap-closure program (alongside Module 13/Inventory) — not an extension of existing Freightbase code, a full subsystem. Freightbase currently has only a bare `Invoice`/`Payment` pair (basic client billing); Thosmamis has an entire HR-finance layer on top of that: monthly payroll with a real approval→pay→reversal state machine, employee loans with a 4-stage approval chain, salary advances, disciplinary fines, and a generic deduction-tracking model that ties loans/fines/advances into the next salary run automatically. It's also the module blocking two others: Module 4 Phase D (trip additional charges need to feed an invoice line item) and Module 2 Phase B (Client 360 wants payroll/AR data it can't have without this).

## 2. Scope

**Phase A (this pass) — Salary core lifecycle + Invoice depth:**
- `Salary` model with a real approve/reject/bulk-approve → pay/bulk-pay → cancel-payment state machine, real branch debit (not a boolean flag)
- `SalaryBulkPaymentBatch` — batch-pay multiple salaries in one transfer, with cancellation reversing the whole batch
- Extend Freightbase's existing `Invoice` (currently bare) with Thosmamis's real depth: server-generated invoice numbers, `InvoiceLineItem`, `InvoicePayment` (extending the existing `Payment` model), sent/cancel/amendment lifecycle
- **Not this phase, deliberately deferred, not forgotten:**
  - Salary's automatic deduction calculation from loans/fines/advances (`Salary.calculate_deductions()`/`_apply_payment_deduction_side_effects()`) — genuinely cannot be built correctly until `Loan`/`Fine`/`AdvanceSalaryRequest` exist (Phase B). Phase A's `Salary.deductions` is a plain manually-entered amount, same shape the field already has, just without the automatic linkage. See `rules.md`.
  - `ProjectedEndOfMonthView`/`...PreviewView`/`GenerateSalariesFromProjectedView` — a genuinely separate preview-then-commit subsystem for generating a month's salary batch from current employee data, not a small addition to the state machine above. Own phase or its own follow-on.
  - `SalaryBulkExportTxtView` — tied to a specific bank's bulk-payment upload file format. The flat file's own tenant-configuration note already flagged this as unconfirmable without a sample file from the business; still true, not resolved by re-verification.
  - `InvoiceLineItem.additional_charge`/`InvoicePayment.trip_payment` — both FK to Module 4 Phase D models (`TripAdditionalCharge`, `TripPayment`) that don't exist in Freightbase yet. `InvoiceLineItem.truck_assignment` *is* ported (Module 4's `TruckAssignment` exists); the other two links wait for Module 4 Phase D.

**Phase B (done, 2026-08-11) — Loans, advances, fines, and wiring deductions into Salary:**
- `Loan` (4-stage approval: guarantor → HOD → accountant → management) + `LoanPayment`
- `AdvanceSalaryRequest`, `Fine`, `DeductionPayment` (plain FK to `Fine`, not the generic FK to Loan/Fine originally scoped here — see `rules.md`, Loan deductions turned out to always go through `LoanPayment` instead in the real code)
- Wired `Salary.calculate_deductions()`/payment-time deduction side effects for real, now that the models exist — and fixed a real double-deduction bug found in Thosmamis's own guard logic in the process (see `rules.md`)

**Phase C (done, 2026-08-11) — Salary estimate / employee self-service:**
- `Salary.estimate_deductions_for()` — a real implementation, unlike Thosmamis's own `User.salary_estimate()`, which is a stub in the live reference repo (see `rules.md`)
- `MyLoansView`/`GuarantorLoansView`/`MySalariesView`-equivalent self-service endpoints

**Phase D (this pass) — PayrollProfile + projected EOM + bank TXT:**
- Tenant-scoped `PayrollProfile` (`base_salary`, `currency`, `payment_method`, `account_number`) — Thosmamis stored these on `User`; Freightbase cannot, `User` is shared-schema
- Projected end-of-month JSON preview → generate (pre-approved salary rows), using `Salary.calculate_deductions()` as the single deduction engine
- WeasyPrint PDF preview grouped by department
- Bank bulk-upload TXT, Thosmamis format as-is (hardcoded bank/branch codes `3,3`)
- HTTP `recalculate-deductions` and `can_*` serializer flags for the frontend

## 3. User stories

- As a cashier, I need to pay an approved salary (single or in a batch) and have it debit a real branch balance, so payroll is never a status flag with no money behind it.
- As an accountant, I need to reverse a salary payment (or a whole bulk batch) if it was made in error, with the branch balance correctly credited back.
- As a client-facing coordinator, I need an invoice to carry line items and a payment history, not just a single total, so a client invoice reflects what was actually billed and paid.
- As an employee, I need to request a loan with a specific person named as guarantor, and have the guarantor stage gated to that specific person, not any HOD. (Phase B)
- As a payroll accountant, I need loan/fine/advance deductions to apply automatically to the next salary run. (Phase B)
- As an employee, I need to view my own salary estimate net of active deductions. (Phase C)
- As a payroll accountant, I need to preview next month's salaries from current compensation and deductions, get a PDF signed off, then generate the batch. (Phase D)
- As a cashier, I need a bank TXT file of unpaid bank salaries in the format the bank already accepts. (Phase D)

## 4. Acceptance criteria

- [x] A salary can be approved, paid (debiting a real branch balance, single or bulk), and the payment reversed if needed — verified by tests, not just the model existing. (Phase A)
- [x] An invoice can carry multiple line items and multiple payments, with totals/status recomputed correctly from both. (Phase A)
- [x] Invoice numbers are generated server-side, concurrency-safe. (Phase A)
- [x] The 4-stage loan approval chain matches Thosmamis's behavior, including the guarantor stage being scoped to the specific named guarantor. (Phase B)
- [x] Loan/fine/advance deductions apply automatically to the next salary run, and applying them twice does not double-deduct. (Phase B)
- [x] An employee can view their own salary deduction estimate, scoped to their own real active loans/fines/advances. (Phase C)
- [x] A month's payroll can be previewed from `PayrollProfile` + live deductions, generated as pre-approved unpaid `Salary` rows, and exported as a bank TXT. (Phase D)

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 (Branch) | Salary/loan/advance payments debit a real branch balance | Met |
| Module 1 (role layer) | Loan/advance approval gates need MD/HOD-equivalent checks | Met |

| Blocks | Why |
|---|---|
| Module 4 Phase D | `TripAdditionalCharge`/`TripPayment` are designed to feed `InvoiceLineItem`/`InvoicePayment` — those FKs are stubbed out until both sides exist |
| Module 2 Phase B (Client 360) | Wants payroll/AR data this module provides |

## 6. Success metrics

- Zero instances of a salary or invoice payment recorded without a matching real branch-balance change or payment record — verified by tests asserting the actual balance/record, not just a status field.

# Module 5: Finance (Payroll / HR-Finance) — Architecture

## 1. System context

`apps.finance` is a `TENANT_APPS` entry (already registered — this module extends an existing app, unlike Module 3/4 which needed a split). `Salary`/`SalaryBulkPaymentBatch` (new, Phase A) and `Invoice`/`InvoiceLineItem`/`Payment` (extended/new, Phase A) all live here. `Salary.employee` FKs to `accounts.User` (a `SHARED_APPS` model, public schema) — same cross-schema-safe pattern every other tenant-scoped "who did this" FK in the program already uses (e.g. `ClearanceFile.assigned_to`). `Salary.branch`/`SalaryBulkPaymentBatch.branch` FK to `branches.Branch` (tenant-scoped, same schema — no cross-schema concern).

Loan/Fine/AdvanceSalaryRequest/DeductionPayment (Phase B) will also live in `apps.finance`, matching Thosmamis's own placement (all seven models live in Thosmamis's single `apps.finance`, not split across apps) — no new app needed for this module, unlike Module 3/4's `apps.operations` split.

## 2. Data model (Phase A)

### `Salary` (new)
| Field | Type | Notes |
|---|---|---|
| `employee` | FK → `accounts.User`, `related_name="salaries"`, CASCADE | matches Thosmamis's `user` field, renamed for clarity against `paid_by`/`approved_by` |
| `month` / `year` | PositiveSmallInteger (1-12 choices) / PositiveInteger | `unique_together = [employee, month, year]` — one salary record per employee per month, matches Thosmamis exactly |
| `base_salary` / `deductions` / `bonuses` / `total_amount` | Decimal | `total_amount` computed on `save()`: `max(base_salary - deductions + bonuses, 0)`. **Phase A: `deductions` is a plain manually-entered amount** — no automatic loan/fine/advance linkage yet (see `rules.md`) |
| `currency` | choice TZS/USD/ZMW, default TZS | |
| `approval_status` | pending/approved/rejected, default pending | |
| `approved_by` / `approved_at` / `approval_notes` | FK/DateTime/Text | |
| `payment_status` | not_paid/paid, default not_paid | |
| `payment_method` | cash/bank/cheque/mobile, default bank | |
| `paid_by` / `paid_at` | FK → User / DateTime | |
| `branch` | FK → `branches.Branch`, SET_NULL, `related_name="salaries"` | cashier's branch at payment time |
| `transaction_charges` | Decimal, default 0 | added to the branch debit, not to `total_amount` — matches Thosmamis's `get_total_payment_amount()` |
| `reference_number` / `payment_notes` | Char/Text | |
| `bulk_payment_batch` | FK → `finance.SalaryBulkPaymentBatch`, SET_NULL, `related_name="salaries"` | null unless paid as part of a batch |

Not ported: `payment_method`'s per-method transaction-charge auto-defaulting logic in Thosmamis's serializer layer (tenant-specific bank fee schedules — a config concern, not a model concern; each payment call passes its own `transaction_charges` explicitly). Not ported: `cashier_issued_payment` (redundant with `paid_by` in Freightbase's flatter model — Thosmamis keeps both because `paid_by` can differ from the processing cashier in its workflow; Freightbase's single-actor `process_payment()` call makes them always identical, so one field suffices).

### `SalaryBulkPaymentBatch` (new)
Mirrors `apps.cash.models.bulk_payment.BulkPaymentBatch` almost exactly (same field shape: `branch`, `currency`, `total_charges`, `payment_method`, `processed_by`, `reference_number`, `notes`, `cancelled_at`/`cancelled_by`) — reusing that already-proven, already-tested pattern (including its fix for a real bug found in Thosmamis's own bulk-pay: Thosmamis's bulk salary payment marks every salary "Paid" without ever debiting the branch for any salary's principal, only for the shared `total_charges` — confirmed by reading `SalaryBulkPaymentBatch.cancel_bulk_payment()`, which reverses per-salary payments that its own `pay` path never actually created a matching debit for on the principal side. Freightbase's version debits the branch for every salary's principal individually, same as `BulkPaymentBatch.pay()` does for cash requests) — see `memory.md`.

### `Invoice` (extended)
New fields: `sent_date`, `sent_by` (FK User, SET_NULL), `cancelled_date`, `cancelled_by` (FK User, SET_NULL), `cancellation_reason`, `is_amended` (bool, default False), `amended_at`. `invoice_number` changed from a plain unique `CharField` (previously expected to be supplied by the caller — untested assumption from the original models-only pass) to `editable=False`, server-generated via `_next_invoice_number()`, same `select_for_update`-then-allocate technique as `ClearanceFile._next_file_number()`/`CashRequest._next_request_number()` — **concurrency-safe, unlike Thosmamis's own `generate_invoice_number()`**, which has no locking at all (a real, live race condition — two invoices created in the same second can compute the same "last invoice + 1" and collide; confirmed by reading the method directly, not assumed). Format: `INV-{year}-{seq:04d}`, matching `ClearanceFile`'s `CF-{year}-{seq:04d}` house style rather than Thosmamis's 3-digit padding.

Kept unchanged: `clearance_file`/`trip` dual explicit FK design (not switched to Thosmamis's `GenericForeignKey`-to-trip-only approach) — both FKs already exist, are already referenced by `apps.cash`, and Freightbase already has two real invoice sources (clearance and transport) where Thosmamis currently has one live source (trip) with the GFK's `limit_choices_to` hardcoded to `transportationtrip` alone. An explicit dual FK is simpler and no less correct for two known sources than a generic relation designed for extensibility Freightbase doesn't need yet.

### `InvoiceLineItem` (new)
| Field | Type | Notes |
|---|---|---|
| `invoice` | FK → `Invoice`, CASCADE, `related_name="line_items"` | |
| `truck_assignment` | FK → `transportation.TruckAssignment`, SET_NULL, null/blank, `related_name="invoice_line_items"` | ported — `TruckAssignment` already exists (Module 4 Phase A) |
| `description` / `quantity` / `unit_price` / `total_amount` | Text/Decimal/Decimal/Decimal | `total_amount` computed on `save()` (`quantity * unit_price`); saving a line item recomputes the parent invoice's `subtotal`/`total_amount`/`outstanding_amount` from all its active line items, matching Thosmamis's `InvoiceLineItem.save()` exactly |
| `line_order` | PositiveInteger, default 0 | |

Not ported this phase: `additional_charge` (`OneToOneField` → `transportation.TripAdditionalCharge`) — that model doesn't exist yet (Module 4 Phase D). `InvoiceLineItem` is a `StatusModel` (not `TimeStampedModel`) so its reverse relation (`invoice.line_items`) is soft-delete-aware the same way `Payment`'s already is — a line item is voided via `soft_delete()`, not hard-deleted, keeping the recompute-from-active-children pattern intact.

### `Payment` (extended)
New field: `notes` (TextField, blank) — Thosmamis's `InvoicePayment.notes` equivalent; every other field already matched (`amount`, `payment_date`, `method`↔`payment_method`, `reference`↔`reference_number`). Not ported: a per-payment `currency` field (Thosmamis's `InvoicePayment.currency` is redundant with its invoice's currency in every real row read during re-verification — no evidence of a tenant ever recording a payment in a currency different from the invoice's own) and `trip_payment` FK (→ `transportation.TripPayment`, doesn't exist yet — Module 4 Phase D).

`Invoice.record_payment(amount, payment_date, method, reference, notes, user)` (new) — single choke point that creates a `Payment` and calls `update_status_from_payments()`, replacing the view's previous inline duplicate of the same two steps (`apps/finance/views/invoices.py`'s old `record_payment` action) — matches the one-function-owns-the-mutation pattern established by `CashRequest.process_payment()`/`trip_lifecycle.py` throughout this program.

## 3. Data-flow maps (RULES.md §4 template)

### Salary approve / reject / bulk-approve
- **Source:** `POST /api/v1/salaries/{id}/approve/`, `.../reject/`, `POST /api/v1/salaries/bulk-approve/`
- **Used by:** `process_payment()` below (`is_approved()` gate)
- **Altered by:** `Salary.approve()`/`reject()` — sets `approval_status`, `approved_by`, `approved_at`, `approval_notes`
- **Final destination:** `finance_salary` table, tenant schema
- **Tenant isolation check:** `SalaryViewSet.get_queryset()` tenant-scoped like every other endpoint in this program; confirmed by test

### Salary pay / bulk-pay / cancel-payment
- **Source:** `POST /api/v1/salaries/{id}/pay/`, `POST /api/v1/salaries/bulk-pay/`, `POST /api/v1/salaries/{id}/cancel-payment/`
- **Used by:** nothing downstream yet (Phase B's deduction wiring will read `payment_status`)
- **Altered by:** `Salary.process_payment()`/`SalaryBulkPaymentBatch.pay()`/`cancel_payment()` — real branch debit/credit via `select_for_update`/`BranchTransaction`, following `VehicleFine.process_payment()`'s proven pattern (Module 4 Phase B) rather than Thosmamis's actual mechanism (`BranchPaymentMixin` signal)
- **Final destination:** `finance_salary`/`finance_salarybulkpaymentbatch` tables; `branches_branch.balance_<currency>`; `branches_branchtransaction` (new row per salary, plus one for shared batch charges)
- **Tenant isolation check:** all tenant-scoped by schema; `Branch.objects.select_for_update()` only ever resolves within the requesting tenant's own schema — confirmed by cross-tenant isolation test

### Invoice line items / payments / lifecycle (send / cancel / record-payment)
- **Source:** `POST/PATCH/DELETE /api/v1/invoice-line-items/...`, `POST /api/v1/invoices/{id}/{send|cancel|record-payment}/`
- **Used by:** `InvoiceLineItem.save()` recomputes invoice totals; `record_payment`/payment deletion recompute `invoice_status` via `update_status_from_payments()`
- **Altered by:** `Invoice.mark_as_sent()`/`cancel()`/`mark_amended()`/`record_payment()`/`update_status_from_payments()`, `InvoiceLineItem.save()`
- **Final destination:** `finance_invoice`, `finance_invoicelineitem`, `finance_payment` tables, tenant schema
- **Tenant isolation check:** all tenant-scoped by schema; confirmed by test

## 4. Coupling points for later phases/modules — documented, not built

**Phase B (Loan/Fine/AdvanceSalaryRequest/DeductionPayment):** `Salary.calculate_deductions()`/`_apply_payment_deduction_side_effects()` belong in `apps/finance/models/salary.py`, called from `process_payment()`/`mark_as_paid()` right where Phase A's plain `deductions` field is currently just read as-is. Do not build Phase B's models first and bolt the wiring on after without re-reading Thosmamis's `Salary.calculate_deductions()` (read in full this session — see `memory.md`) to confirm the `start_date <= salary month/year` gating logic and the "lesser of monthly payment or remaining balance" rule are both still accurately understood.

**Module 4 Phase D (trip financials):** `InvoiceLineItem.additional_charge` (→ `TripAdditionalCharge`) and `Payment.trip_payment`-equivalent (→ `TripPayment`) both wait for that phase's models to exist. When it lands, re-read this module's `InvoiceLineItem.save()` before adding the FK — Thosmamis's version structurally skips quotation-sync recompute for any line item with `additional_charge` set (a charge-mirror row, not a truck-assignment-driven row), a distinction that must be preserved.

## 5. Data model (Phase B, 2026-08-11)

### `Loan` (new)
4-stage approval chain (`guarantor_approval_status`/`hod_approval_status`/`accountant_approval_status`/`final_approval_status`, each with its own `_comment`/`_approval_timestamp` and an approver FK except `guarantor`, which is the loan's own `guarantor` FK). `employee` (renamed from Thosmamis's `user_own_loan`, matching `Salary.employee`'s naming). `end_date` auto-computed on save from `start_date` + `loan_term_months` via a small local `_add_months()` helper (calendar-arithmetic, avoids adding `python-dateutil` as a direct dependency for the one thing Thosmamis's `relativedelta` is used for). `approve_at_level(level, action, user, comment)` is the single choke point for the whole chain — enforces sequencing/already-decided guards and the guarantor identity check; does **not** check HOD/Accountant/Management role membership (that's `LoanViewSet.approve`'s job via `apps.finance.permissions`, see `rules.md`). `process_payment()` real branch debit, same `select_for_update`/`BranchTransaction` pattern as `Salary`/`VehicleFine`. No `cancel_payment()` — confirmed Thosmamis has no loan-disbursement-cancellation feature anywhere in `loan.py`/`loan_views.py`.

### `LoanPayment` (new)
Monthly repayment installment against a disbursed `Loan` — distinct from `Loan.process_payment()` (the initial disbursement). `save()`/`void()` recompute `Loan.repayment_status` from active `loan_payments`. Read-only via API (created internally by `Salary`'s deduction wiring, matching Thosmamis: no create view exists for it there either — `LoanPaymentRecordSerializer` is defined but never wired to a view).

### `Fine` (new)
HR/disciplinary fine, distinct from `fleet.VehicleFine` (traffic/vehicle violations, a different domain, paid directly). `employee`, `amount`, `start_date`/`fine_term_months`/`end_date` (same auto-compute pattern as `Loan`), `payment_status`, `deduction_status` (active/paused/cancelled — `set_deduction_status()` enforces "a paid fine can only move to cancelled", matching `FineStatusUpdateView`'s guard exactly). No manual `pay` action — Thosmamis's own `FinePaymentView` is a placeholder that always responds "fines are automatically deducted from salary, no manual payment required" (confirmed real, not a gap).

### `AdvanceSalaryRequest` (new)
Employee-initiated (any tenant member), Management-only (Owner/Admin) approval via `approve()`/`reject()`, Finance-only `mark_as_paid()`. Deducted from salary in the month it's issued (`request_date__year/month` matched against the salary being processed).

### `DeductionPayment` (new)
Plain FK to `Fine` (not a GenericForeignKey to Loan+Fine — see `rules.md`'s decision). `save()`/`void()` recompute `Fine.payment_status`. Read-only via API — no dedicated view exists for it in Thosmamis either (grepped the whole reference repo, confirmed absent).

### `Salary` (extended)
`calculate_deductions()` — read-only sum of this month's active loan/fine/advance deductions, ported field-for-field from Thosmamis including the "started on or before this salary month/year" gate and the "lesser of monthly payment or remaining balance" rule. `recalculate_deductions()` — explicit, caller-invoked (not run automatically on every `save()`, matching Thosmamis). `_apply_payment_deduction_side_effects()` — called from `process_payment()`, creates the actual `LoanPayment`/`DeductionPayment` records and flips matching advances' `is_deducted` flag. **Fixed a real bug in the double-deduction guard** — see `rules.md`. `cancel_payment()` reverses the branch debit and matching advances' `is_deducted` flag, but not any `LoanPayment`/`DeductionPayment` records already created — a real asymmetry in Thosmamis's own implementation, ported as-is rather than "fixed" (see the model docstring for why).

## 6. Data-flow maps, Phase B (RULES.md §4 template)

### Loan.approve_at_level (all four stages)
- **Source:** `POST /api/v1/loans/{id}/approve/` — body selects `level`
- **Used by:** `Loan.process_payment()` (`is_fully_approved()` gate); `Salary.calculate_deductions()`/`_apply_payment_deduction_side_effects()` (reads `payment_status`/`final_approval_status`/`repayment_status`)
- **Altered by:** `Loan.approve_at_level()` — one function per call, sequencing enforced inline
- **Final destination:** `finance_loan` table, tenant schema
- **Tenant isolation check:** `LoanViewSet.get_queryset()` tenant-scoped like every other endpoint in this program; confirmed by test

### Loan.process_payment / Salary deduction wiring
- **Source:** `POST /api/v1/loans/{id}/pay/`; `POST /api/v1/salaries/{id}/pay/` (triggers the deduction side effects as a consequence, not a separate call)
- **Used by:** nothing downstream yet
- **Altered by:** `Loan.process_payment()`, `Salary._apply_payment_deduction_side_effects()` — real branch debit for the loan disbursement; `LoanPayment`/`DeductionPayment` creation and advance `is_deducted` flips are ledger-only (no second branch movement — the money already moved when the salary itself was paid)
- **Final destination:** `finance_loan`, `finance_loanpayment`, `finance_deductionpayment`, `finance_advancesalaryrequest` tables; `branches_branch.balance_<currency>`; `branches_branchtransaction` (loan disbursement only)
- **Tenant isolation check:** all tenant-scoped by schema; confirmed by test, including a disbursement concurrency test

## 7. Self-service surface (Phase C, 2026-08-11)

`Salary.estimate_deductions_for(employee, month=None, year=None, base_salary=None)` — builds an unsaved `Salary(employee=..., month=..., year=...)` and calls `calculate_deductions()` on it, so the estimate always uses the exact same logic as a real salary run rather than a parallel implementation that could drift. Defaults to the current month/year. `base_salary` is optional (Freightbase has no per-tenant "current base salary" field on `User`/`Membership` the way Thosmamis's `User.base_salary` does — see `rules.md`); when omitted, the response reports the deduction total only, not a net figure.

`SalaryViewSet.mine`/`my_deduction_estimate`, `LoanViewSet.mine`/`as_guarantor` — plain `@action(detail=False)` list endpoints filtering the same `get_queryset()` every other action on the viewset uses, scoped to `request.user`. No new permission class needed: `IsTenantMember` already guarantees the requester is a real member of the tenant, and the `employee=request.user`/`guarantor=request.user` filter is the entire self-service boundary.

Phase D: when `base_salary` is omitted, `estimate_deductions_for()` now reads `PayrollProfile.base_salary` for that employee (if any) so the net figure is available without a query param.

## 8. Data model (Phase D, 2026-08-20)

### `PayrollProfile` (new)
One compensation row per employee in the tenant schema. `employee` is a OneToOne → `accounts.User`. Fields: `base_salary`, `currency` (TZS/USD/ZMW), `payment_method` (cash/bank/cheque/mobile), `account_number`. Soft-delete via `StatusModel`. Not on `Membership` — that table is shared-schema and would leak pay data across tenants.

## 9. Data-flow maps, Phase D (RULES.md §4 template)

### Projected EOM preview
- **Source:** `GET /api/v1/salaries/projected-eom/?month=&year=`
- **Used by / read by:** `PayrollProfile` (base salary, currency, payment method, account number); `Salary.calculate_deductions()` / `loan_deduction_lines()` on an unsaved Salary; `Salary` rows for the period (to exclude already-generated employees); `home_department_for()` for PDF grouping
- **Altered by / written to:** none (read-only)
- **Final destination:** JSON payload consumed by the Projected EOM screen and by the PDF preview
- **Tenant isolation check:** `PayrollProfile` and `Salary` live in the tenant schema; `TenantScopedMixin` + `IsTenantMember`

### Generate salaries from projected
- **Source:** `POST /api/v1/salaries/generate-from-projected/`
- **Used by / read by:** same as preview; `approved_by_user_id` resolved against public `User` + this tenant's active `Membership`
- **Altered by / written to:** creates `Salary` rows with `approval_status=approved`, `payment_status=not_paid`. Does **not** create `LoanPayment`/`DeductionPayment` or flip advances — that stays on `process_payment()`.
- **Final destination:** `finance_salary` table; later pay/bulk-pay/TXT export
- **Tenant isolation check:** Salary unique_together is per tenant schema; generate is IsFinance; cross-tenant test asserts tenant B cannot see generated rows

### Bank TXT export
- **Source:** `POST /api/v1/salaries/bulk-export-txt/`
- **Used by / read by:** unpaid active `Salary` rows + each employee's `PayrollProfile.account_number` / `payment_method`
- **Altered by / written to:** none
- **Final destination:** `text/plain` attachment `salaries_bulk_{year}_{MM}.txt`
- **Tenant isolation check:** queryset is tenant-schema `Salary.internal`; IDs from another tenant 400 as not found

### PayrollProfile bulk upsert
- **Source:** `POST /api/v1/payroll-profiles/bulk-upsert/`
- **Used by / read by:** active `Membership` for this tenant (employee must be a member); existing `PayrollProfile` rows via `update_or_create`
- **Altered by / written to:** `finance_payrollprofile` (create or update, revive soft-deleted)
- **Final destination:** same as single-row write — EOM, TXT, estimate
- **Tenant isolation check:** tenant schema + active-membership gate on every employee id; atomic transaction so a bad row saves nothing

### PayrollProfile write
- **Source:** `POST/PATCH /api/v1/payroll-profiles/`
- **Used by / read by:** projected EOM, generate, bank TXT, `estimate_deductions_for()`
- **Altered by / written to:** `finance_payrollprofile`
- **Final destination:** compensation source of truth for the tenant
- **Tenant isolation check:** tenant schema + OneToOne; cross-tenant test

### Billing pages: list and make draft (2026-11-14)
- **Source:** `GET /api/v1/clearance-billing/`, `GET /api/v1/transport-billing/` (any tenant member); `POST .../make-draft/` from a "To invoice" row (Finance, Owner, Admin or HOD).
- **Used by / read by:** `apps.finance.services.billing` reads `ClearanceFile` (`quotation_agreed + agency_fee + debt_note`) or `Trip` (`quotation_amount` + active `TripAdditionalCharge`s in the trip currency — the trip finance tab's own "total billable"), and the live (not deleted, not cancelled) `Invoice`s on them in the same currency. An invoice's state is derived from `total_amount`, `paid_amount` and `due_date`.
- **Altered by / written to:** the list writes nothing. Make draft: 1. locks the file / trip row; 2. creates one `Invoice` (`draft`, numbered by `apps.sequences`); 3. creates its `InvoiceLineItem`s, whose save recomputes the invoice totals. All in one transaction.
- **Final destination:** the draft appears on the Draft tab and on `/invoices`; sending and paying use the existing invoice endpoints.
- **Tenant isolation check:** every queryset is `ClearanceFile.internal` / `Trip.internal` / `Invoice.internal` inside the tenant schema; `test_unknown_tab_is_refused_and_tenants_see_only_their_own` covers list and make-draft across tenants.

### Client receipt: record, apply credit, cancel (2026-11-14)
- **Source:** `POST /api/v1/client-receipts/`, `.../apply-credit/`, `.../<id>/cancel/`, called by Finance from the Payments tab of a billing page.
- **Used by / read by:** `apps.finance.services.receipts` reads the client's open `Invoice`s in the receipt's currency (locked with `select_for_update` before amounts are checked), and, for credit, the client's uncancelled `ClientReceipt`s (locked) and their active splits.
- **Altered by / written to:** record — 1. `ClientReceipt` (numbered `RCT-<year>-<n>` by `apps.sequences`); 2. per split, a `Payment` with `receipt` set; 3. for a split onto a trip's invoice, a confirmed `TripPayment` linked from the `Payment`; 4. `Invoice.paid_amount` / `invoice_status` via `update_status_from_payments()`. Cancel — each split `Payment` soft-deleted, its `TripPayment` set to `cancelled`, each invoice recomputed, then `cancelled_at/by/reason` on the receipt. Each operation is one transaction. **No branch balance is touched**: this is banked client money, not office cash.
- **Final destination:** invoices' paid / outstanding feed both billing pages and `/invoices`; `TripPayment` feeds the trip finance tab's "payments received"; `ClientReceipt.unallocated()` is the client's credit.
- **Tenant isolation check:** `ClientReceipt.internal`, `Invoice.internal` and `Client.internal` inside the tenant schema; an invoice id from another tenant is simply not found (`test_receipts_are_isolated_across_tenants`).


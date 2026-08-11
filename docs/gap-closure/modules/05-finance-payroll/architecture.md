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

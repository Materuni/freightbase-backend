# Module 5: Finance (Payroll / HR-Finance) — Memory Log

---

### 2026-08-20 — Phase D complete (PayrollProfile, projected EOM, PDF, bank TXT)

**Who/what:** same agent session as the re-verification entry below.

**What was built:**
- `PayrollProfile` + `/api/v1/payroll-profiles/` (Finance-or-Management write; `mine/`)
- `POST /api/v1/salaries/{id}/recalculate-deductions/`
- Salary `can_approve`/`can_reject`/`can_pay`/`can_cancel_payment`; Loan `can_approve_at`/`can_pay`
- Projected EOM JSON + generate using `Salary.calculate_deductions()`; mixed-currency generate rejected
- WeasyPrint PDF (`projected-eom/preview/`, 503 if missing); Docker system libs; `weasyprint>=63.1,<64`
- Bank TXT `bulk-export-txt/` in Thosmamis format (hardcoded `3,3`; no `_THREE_NAME_EMAILS`)
- Tests: `test_payroll_profile.py`, `test_projected_eom.py`. Full `apps/finance/tests`: 114 passed (2026-08-20).

**What surprised you:** isolation test originally treated empty `results` as a fallback dict (`results or data`) and failed; fixed to prefer the paginated list. Thosmamis EOM loan filter still must not be copied — it omits `final_approval_status='Final_approval'`.

**Next person should know:** generate creates pre-approved unpaid `Salary` rows; deduction side effects still happen on **pay**, not generate. `estimate_deductions_for()` now falls back to `PayrollProfile.base_salary`. Frontend kit is `freightbase-frontend/docs/gap-closure/modules/05-finance-payroll/`. Full backend suite 2026-08-20: 535 passed, 1 failed (`test_trip_status_not_writable_via_patch`) because `TripSerializer.read_only_fields` had been nested inside `get_truck_count` (unrelated dirty trip/fx work on this branch). Restored `read_only_fields` onto `Meta`; that test now passes. Do not lump remaining trip/fleet dirty files into the payroll commit.

---

### 2026-08-20 — Re-verification + Phase D start (PayrollProfile, projected EOM, PDF, bank TXT)

**Who/what:** agent session implementing the confirmed Phase D + UI plan.

**What was checked:**
- `git log --oneline -- apps/finance/` since 2026-08-11: Phase A/B/C commits plus Module 1 Phase E leave requests and Module 4 Phase D invoice additional_charge — none of those add projected EOM or a compensation profile.
- Spot-checked live Freightbase: `apps/finance/urls.py` (no projected-eom / bulk-export-txt / payroll-profiles); `Salary.calculate_deductions()` / `estimate_deductions_for()` present; `User`/`Membership` have no `base_salary`/`account_number`; no WeasyPrint in `requirements/base.txt`.
- Re-read Thosmamis `salary_views.py` `_build_projected_eom_data` (L43–201), `SalaryBulkExportTxtView` (L797–881), `ProjectedEndOfMonthPreviewView` (L931–1021), `GenerateSalariesFromProjectedView` (L1024–1201). Confirmed Thosmamis EOM loan filter omits `final_approval_status='Final_approval'` while `Salary.calculate_deductions()` requires it.

**What was found:**
Phases A–C claims still hold. Remaining gap is exactly what `phases.md` had parked as out of scope: EOM preview/generate, PDF, bank TXT, and no persistent compensation fields. Frontend Module 5 flat file is stale (still says backend not started).

**Decisions made:**
- `PayrollProfile` in `apps.finance` (tenant schema), not `Membership` (shared schema).
- EOM and generate call `Salary.calculate_deductions()` — do not port Thosmamis's parallel EOM loan filter.
- Bank TXT format/validation ported as-is, including hardcoded `3,3` bank/branch columns. `_THREE_NAME_EMAILS` (Thosma staff emails) not ported.
- Mixed-currency generate is rejected rather than summing incomparable currencies.
- Generate still skips deduction side effects — those stay on `process_payment()`.

**Next steps / open questions:**
Implement D1–D4 then the frontend six-file kit + screens.

---

### 2026-08-11 — Re-verification + Phase A scaffold and implementation

**Who/what:** agent session, continuing the same gap-closure program session that caught and fully remediated a wrong-reference-repo mistake in Modules 3 and 4 (see those modules' `memory.md` and the program-wide `README.md` cross-module findings). This module's re-verification was performed entirely against the confirmed-correct repo from the start — no correction needed here.

**What was checked:**
Confirmed `git remote -v` for `/Users/codenamuniko/Development/Office/Thosma/Projects/Thosmamis/Backend/thosmamis_backend` resolves to `thosmalogistics/thosmamis_backend`. Read in full: `apps/finance/models/salary.py` (604 lines), `invoice.py` (538 lines, all three classes: `Invoice`, `InvoiceLineItem`, `InvoicePayment`), `loan.py` (361 lines), `fine.py` (129 lines), `advance_salary.py` (166 lines), `deduction_payment.py` (82 lines), `salary_bulk_payment.py` (110 lines). Surveyed view class names for all 5 finance view files (`salary_views.py`, `loan_views.py`, `advance_salary_views.py`, `fine_views.py`, `invoice_views.py`). Read `SalaryApproveView`/`RejectView`/`BulkApproveView` bodies in full to confirm the actual permission gate (`request.user.can_approve_requests()`, not just the class-level `[IsAuthenticated]` — a reminder that Thosmamis frequently puts its real authorization logic inline in the view body rather than in `permission_classes`, a pattern already learned the hard way in Module 3's `CanActOnClearanceFile` work). Read Freightbase's existing `apps/finance` state directly before writing any "current state" claim: `models/invoice.py`, `models/payment.py`, `views/invoices.py`, `views/payments.py`, `serializers/*`, `urls.py`, `admin.py`. Read `apps/branches/models/branch.py`, `apps/branches/models/transaction.py`, `apps/core/permissions.py`, `apps/core/models/status.py` (Module 1's foundation this module depends on) and `apps/cash/models/bulk_payment.py`, `apps/fleet/models/vehicle_fine.py` (this program's own established branch-debit/bulk-batch patterns) directly rather than trusting their docs.

**What was found:**
- Freightbase's existing `Invoice`/`Payment` pair is real and matches its own docs — no stale claims to correct here, unlike Modules 3/4.
- Thosmamis's `generate_invoice_number()` has no locking at all — a genuine, live concurrency bug (two invoices created in the same second can collide). Confirmed by reading the method directly (`invoice.py:229-252`), not assumed from a doc.
- Thosmamis's own bulk salary payment (`SalaryBulkPaymentBatch`) has the same real bug Module 8's `memory.md` already documented for `BulkPaymentBatch`/cash requests: it marks every salary "Paid" without ever debiting the branch for any salary's principal — only the shared `total_charges` actually touches a branch balance. Confirmed by reading `cancel_bulk_payment()`, which reverses per-salary payments its own `pay` path never created a matching debit for.
- `SalaryApproveView`/`RejectView`/`BulkApproveView` gate on `request.user.can_approve_requests()`, a role check read inline in the view body, not represented in `permission_classes = [IsAuthenticated]` at all — matches Freightbase's `IsOwnerOrHOD`. `SalaryPaymentView`/`CancelPaymentView` gate on `IsAccountant` — matches Freightbase's `IsFinance`.
- `Salary.process_payment()` calls `processed_by_user.get_primary_branch()` — Freightbase's `User` has no equivalent; every other payment method already built in this program takes `branch` as an explicit argument instead, so this module matched that instead of inventing a new lookup.

**Decisions made:**
See `rules.md`'s three "Decision:" sections (kept dual-FK on `Invoice`, extended `Payment` in place rather than adding `InvoicePayment`, explicit `branch` argument on `process_payment()`) and `phases.md`'s scoping note (Phase A ships `Salary`'s state machine and `Invoice` depth; deduction auto-calculation, loans/fines/advances themselves, and self-service views are explicitly Phase B/C, not silently dropped).

**Next steps / open questions:**
Phase B needs a real decision (not a default) on `DeductionPayment`'s content-type shape — GenericForeignKey (Thosmamis's choice, limited in practice to Loan/Fine) vs. two explicit nullable FKs. Also needs to confirm `Salary.process_deductions()` (found with a hardcoded `User.objects.get(pk=20)`, appears dead/superseded by `_apply_payment_deduction_side_effects()`) is genuinely unused before deciding not to port anything from it — grep Thosmamis's own codebase for callers of `process_deductions` specifically, don't assume from the hardcoded pk alone.

---

### 2026-08-11 — Phase B: Loans, Fines, Advances, deduction wiring

**Who/what:** same agent session, directly continuing Phase A. User's explicit direction: complete the whole module (Phase B then Phase C) before moving to Module 4 Phase D.

**What was checked:**
Read `loan.py` (361 lines), `fine.py` (129 lines), `advance_salary.py` (166 lines), `deduction_payment.py` (82 lines) in full (re-confirmed from the Phase A pass, re-read again to get exact field/method text since context had been compacted). Read `loan_views.py` in full for the four-stage approval view surface, and `loan_serializers.py`'s `LoanApprovalSerializer.save()` (lines 305–423) in full for the exact per-level gate logic and sequencing rules — this is the real source of truth for the approval chain, not the flat file's summary. Read `fine_views.py` in full, confirming `FinePaymentView` is a literal placeholder ("fines are automatically deducted from salary, no manual payment required") — no manual fine-payment action exists in Thosmamis, so none was built here either. Grepped the entire reference repo for every `DeductionPayment(...)` call site to settle the GFK-vs-explicit-FK question left open in the previous entry.

**What was found:**
- `DeductionPayment` is only ever created for Fine — confirmed via grep across the whole repo (`salary.py`'s two deduction methods are the only two creators; the two migration-tooling references are one-off data-migration/reconciliation commands, not part of the live feature set). Loan deductions always go through `LoanPayment` instead. Resolved the open question: plain FK to `Fine`, not a GFK. See `rules.md`.
- `LoanApprovalSerializer.save()`'s permission checks are inline per-level, not expressed via `permission_classes` at all — same Thosmamis pattern already learned in Phase A (Salary) and Module 3 (`CanActOnClearanceFile`). The "Finance archetype cannot approve at HOD level" defensive check in Thosmamis is redundant in Freightbase, since `Membership.archetype` is a single-valued field per membership (structurally cannot be both `hod` and `finance` at once) — dropped, documented in the code comment, not silently omitted.
- **A real, live money-correctness bug** in `Salary._apply_payment_deduction_side_effects()`'s double-deduction guard: it filters `LoanPayment`/`DeductionPayment` by `payment_date__year/month` (today's date) against the *salary's* month/year, which only coincidentally match if payroll happens to run in the exact month it's for. Caught by writing (not skipping) an idempotency test before assuming the ported logic was correct — `test_payment_side_effects_are_idempotent_on_second_call` failed on the first run with a real duplicate `LoanPayment`, confirmed via a standalone repro script before fixing. Fixed by matching on the salary reference itself. See `rules.md`.
- `FineCreateView`/`FineUpdateView`/`FineStatusUpdateView` all gate on the same inline check (`user.is_superuser or user.is_md() or user.is_finance()`) — mapped to Freightbase's `is_management(request) or is_accountant(request)` (this module's own `permissions.py`, not the program-wide `IsOwnerOrHOD`/`IsFinance`, since neither alone covers "Management OR Finance").
- `LoanPaymentRecordSerializer` and any dedicated `DeductionPayment` view are both defined-but-never-wired or entirely absent in Thosmamis — confirmed both are legitimately read-only/internal-only in Freightbase too, not an oversight.

**Decisions made:**
See `rules.md`'s three new "Decision:" sections (DeductionPayment as plain Fine FK; loan approval-chain role checks live in the view not the model, diverging deliberately from Thosmamis's serializer-does-both layering to stay consistent with this codebase's established Salary/VehicleFine split; the idempotency bug fix). `AdvanceSalaryRequest.approve()`/`reject()` do not check the Management role internally (unlike Thosmamis's model-level `is_md()` check) — the view's `is_management()` check is the sole gate, same reasoning as the loan decision.

**Next steps / open questions:**
Phase C (salary estimate + self-service views) is next, followed by Module 4 Phase D. No open questions carried forward from Phase B — the two items flagged at the end of the Phase A entry are both resolved above.

---

### 2026-08-11 — Phase C: salary estimate + self-service views

**Who/what:** same agent session, directly continuing Phase B. User's explicit direction: complete the whole module before moving to Module 4 Phase D.

**What was checked:**
Grepped `thosmamis_backend` for `salary_estimate`/`get_salary_estimate`, found it defined once, on `accounts.User` (not in `apps/finance` at all). Read `User.salary_estimate()` in full (`accounts/models/user.py:460-499`). Grepped for every `class My*View` across `apps/finance/views/` and `apps/accounts/views/` to get the complete self-service view surface, not just the two named in the flat file's original checklist.

**What was found:**
`User.salary_estimate()` is a stub in the live reference repo — every loan/fine/advance deduction line is commented out with "Note: This will be implemented when Finance module is created," even though `apps.finance`'s `Loan`/`Fine`/`AdvanceSalaryRequest` models exist and work elsewhere in the same codebase (confirmed real and working in this session's own Phase B pass). So the method always returns `base_salary` unchanged as the "estimate," regardless of the employee's actual loans/fines/advances. This is a genuine, live gap in Thosmamis's own current code, not something this session misread. Only three self-service views exist in Thosmamis total: `MyLoansView`, `GuarantorLoansView`, `MySalariesView` — no `MyFinesView`/`MyAdvancesView`, so none were invented for Freightbase either.

**Decisions made:**
Built `Salary.estimate_deductions_for()` as a real implementation (reusing `calculate_deductions()` on an unsaved `Salary` instance) rather than porting Thosmamis's stub — see `rules.md`'s new "Decision" section. This is one of the few places in the whole gap-closure program so far where Freightbase's port is *more complete* than Thosmamis's own live behavior, not just differently-shaped — worth remembering if a future re-verification pass finds Thosmamis's `salary_estimate()` still stubbed and wonders whether Freightbase over-built.

**Next steps / open questions:**
Module 5 (Finance/Payroll) is now feature-complete for Phases A–C. Module 4 Phase D (trip financials/contracts) is next, per the user's original reason for prioritizing this module. None of Module 5's own open questions remain.

---

## 2026-11-14 — Invoices list as a billing page

**Re-verification:** re-read Thosmamis's Billing pages (rows lead with the trip / file number and the client beneath; Outstanding and Overdue tabs; "clients owe" per currency) and this module's `InvoiceViewSet`.

**Built (list only — no new money path):** `InvoiceSerializer` exposes `clearance_file_ref`, `trip_reference` and `is_overdue`; search covers invoice number, client, file number and trip number; `InvoiceFilter` adds `outstanding`, `overdue`, `currency`, `clearance_file` and an invoice-date range; `receivables` adds `by_currency`. `outstanding_invoices()` / `overdue_invoices()` in `apps/finance/filters.py` are the one definition behind both the tabs and the totals.

**Found, not changed:** `receivables`' older `total_outstanding` / `aging` add TZS, USD and ZMW amounts into one figure. Left as is because the dashboard reads it; `by_currency` is the correct figure. The stored `overdue` invoice status is never set by any code path — overdue is derived from the due date.

**Not built:** Thosmamis's client receipts, unused credit, split payments and closing rule.

Tests: `test_invoice_billing_list.py` (5), including a cross-tenant check. `README.md` tracker row unchanged.

## 2026-11-14 — Clearance Billing and Transport Billing pages (lists + make draft)

**Re-verification:** read Thosmamis's `apps/clearance/services/billing_list.py`, `apps/transportation/services/billing_list.py` and `apps/finance/services/billing_common.py` in full.

**Built:** `apps/finance/services/billing.py` and `views/billing.py` — one implementation for both pages. Tabs `to_invoice`, `draft`, `owed`, `overdue`, `paid`, `invoices`; counts, per-currency summary and ageing; make-draft.

**Deliberate differences from Thosmamis:** one set of tabs for both pages (Thosmamis treats a trip's draft as already issued because its trips create their invoice at creation; Shehena's do not, so the send step applies to both). No `no_financials` tab (it needs the dashboard stage annotation Shehena lacks). The first draft for a file lists quotation / agency fee / debt note as recorded; Thosmamis's per-component VAT handling is not ported.

Tests: `test_billing_pages.py` (6).

## 2026-11-14 — Client receipts and client credit

**Re-verification:** read Thosmamis's `apps/finance/models/receipt.py` and `apps/finance/services/receipts.py` in full.

**Built:** `ClientReceipt` (migration `0008_client_receipts`), `Payment.receipt` and `Payment.trip_payment`, `apps/finance/services/receipts.py`, `ClientReceiptViewSet`. Same rules as Thosmamis: one client and currency per receipt, a split never more than the invoice owes, splits never more than the receipt, unused money is credit applied oldest receipt first, cancel needs a reason, a repeated Save records once.

**Fixed on the way:** `Invoice.update_status_from_payments()` left an invoice `partially_paid` when its only payment was removed; it now falls back to `sent` / `draft`. `/payments/` refuses to edit or delete a payment that is a receipt split.

**Found, not changed:** `/payments/` lets any tenant member create, edit or delete a plain payment, and creating one there does not recompute the invoice. `Invoice.record_payment()` accepts more than the invoice owes. Both predate this work.

**Not ported:** Thosmamis's "closing rule" (no closing a file before it is invoiced) and automatic draft invoices kept in step with a file's financials.

Tests: `test_client_receipts.py` (11), including a two-thread race on one invoice and a cross-tenant check.

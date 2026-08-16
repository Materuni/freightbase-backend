# Module 5: Finance (Payroll / HR-Finance) — Memory Log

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

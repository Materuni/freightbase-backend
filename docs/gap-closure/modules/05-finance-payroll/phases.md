# Module 5: Finance (Payroll / HR-Finance) — Phases

> Authoritative implementation tracker. See `../../RULES.md` §3 for the phase-completion gate.

## Phase A — Salary core lifecycle + Invoice depth
**Status:** ✅ Done (2026-08-11)
**Depends on:** Module 1 (Branch, role layer) — met

- [x] `Salary` model: approve/reject/bulk-approve → pay/bulk-pay/cancel-payment state machine, real branch debit
- [x] `SalaryBulkPaymentBatch` model, reusing `BulkPaymentBatch`'s all-or-nothing pattern
- [x] `SalaryViewSet` + `SalaryBulkPaymentBatchViewSet` with the actions in `design.md` §1
- [x] `Invoice` extended: server-generated concurrency-safe `invoice_number`, sent/cancel/amend lifecycle
- [x] `InvoiceLineItem` model + viewset, recomputes parent invoice totals on save/soft-delete
- [x] `Payment` extended with `notes`; `Invoice.record_payment()` single choke point
- [x] Tests: state-machine guards (every invalid transition rejected), real branch balance assertions (not just status flags), bulk-pay/bulk-cancel all-or-nothing, invoice line item recompute, concurrent invoice numbering, cross-tenant isolation
- [x] Docs: this kit's six files; `README.md` tracker row updated
- [x] Full suite passing; committed locally (no push)

## Phase B — Loans, advances, fines, deduction wiring
**Status:** ✅ Done (2026-08-11)
**Depends on:** Phase A (this module) — met

- [x] `Loan` model — 4-stage approval (guarantor → HOD → accountant → management); **guarantor stage is a per-instance FK check (`loan.guarantor == request.user`), not a role-permission class** — enforced in the model (`Loan.approve_at_level()`); HOD/Accountant/Management role checks live in the view (`apps.finance.permissions`), matching this codebase's established model/view split rather than Thosmamis's own serializer-does-both layering
- [x] `LoanPayment` model — read-only via API (created internally by Salary's deduction wiring, matching Thosmamis exactly: no create view exists for it there either)
- [x] `AdvanceSalaryRequest` model — Management-only (Owner/Admin-tier) approval, Finance-only payment marking
- [x] `Fine` model (HR/disciplinary fine — distinct from `fleet.VehicleFine`, different domain); create/edit/deduction-status gated Finance-or-Management; no manual `pay` action (fines are salary-deduction-only, matching Thosmamis's own placeholder `FinePaymentView`)
- [x] `DeductionPayment` model — **decided: plain FK to `Fine`, not a GenericForeignKey to Loan+Fine.** Grepped every `DeductionPayment(...)` call site in `thosmamis_backend`: it is only ever created for Fine — Loan deductions always go through the dedicated `LoanPayment` model instead. A plain FK is a strict simplification of an already Fine-only-in-practice model.
- [x] Wired `Salary.calculate_deductions()`/`_apply_payment_deduction_side_effects()` for real — `Salary.deductions` can now be populated from active loans/fines/advances via `recalculate_deductions()`, and `process_payment()` creates the actual `LoanPayment`/`DeductionPayment` records and flips matching advances' `is_deducted` flag
- [x] **Found and fixed a real bug ported from Thosmamis**: its own already-recorded-this-month guard compares `payment_date__year/month` (today's date, when the deduction runs) against the *salary's* month/year — so unless payroll happens to be processed in the same calendar month it's for, the guard never matches and a second call double-deducts. Fixed by matching on the salary reference itself instead (`description` for LoanPayment, the direct `salary` FK for DeductionPayment). Caught by `test_payment_side_effects_are_idempotent_on_second_call`. See `memory.md`.
- [x] Tests: full 4-stage loan approval chain including guarantor-scoped authorization, self-approval blocks, sequencing guards, real branch-balance assertions for loan disbursement, deduction auto-calculation correctness (loan + fine + advance summed correctly, future-dated loans excluded), the idempotency fix, cross-tenant isolation, loan disbursement concurrency
- [x] Docs updated; `README.md` tracker row updated

## Phase C — Salary estimate / employee self-service
**Status:** ✅ Done (2026-08-11)
**Depends on:** Phase B (needs real loans/fines/advances to estimate against) — met

- [x] `Salary.estimate_deductions_for()` (net of active deductions, without creating a `Salary` record) — **a real improvement over Thosmamis's own live `User.salary_estimate()`**, which is a stub in the reference repo: every loan/fine/advance line is commented out with "will be implemented when Finance module is created," even though that module exists and works elsewhere in the same codebase. Wired for real here since Phase B made it trivial. See `rules.md`.
- [x] Self-service list views: `SalaryViewSet.mine` (`MySalariesView`-equivalent), `LoanViewSet.mine`/`.as_guarantor` (`MyLoansView`/`GuarantorLoansView`-equivalent), scoped to `request.user` regardless of role. No self-service "mine" view for Fine/AdvanceSalaryRequest — confirmed Thosmamis has none either.
- [x] `SalaryViewSet.my_deduction_estimate` — the HTTP surface for `estimate_deductions_for()`, optional `base_salary` query param for the net figure
- [x] Tests: self-service scoping (employee A cannot see employee B's records via `mine`/`as_guarantor`), deduction estimate correctness, cross-tenant isolation (same user, two tenant memberships, zero leakage)
- [x] Docs updated; `README.md` tracker row updated

## Phase D — PayrollProfile + projected EOM + bank TXT
**Status:** ✅ Done (2026-08-20)
**Depends on:** Phases A–C (this module) — met

- [x] `PayrollProfile` model (tenant-scoped, one per employee): `base_salary`, `currency`, `payment_method`, `account_number`. CRUD at `/api/v1/payroll-profiles/`. Finance-or-Management write; any tenant member read.
- [x] `POST /api/v1/salaries/{id}/recalculate-deductions/` — HTTP surface for the existing model method
- [x] `can_approve` / `can_reject` / `can_pay` / `can_cancel_payment` on Salary; `can_approve_at` / `can_pay` on Loan
- [x] `GET /api/v1/salaries/projected-eom/` — JSON preview from profiles + `Salary.calculate_deductions()` (not a parallel Thosmamis EOM formula)
- [x] `POST /api/v1/salaries/generate-from-projected/` — IsFinance; pre-approved unpaid Salary rows; mixed-currency selection rejected
- [x] `GET /api/v1/salaries/projected-eom/preview/` — WeasyPrint PDF, department-grouped; 503 if WeasyPrint missing
- [x] `POST /api/v1/salaries/bulk-export-txt/` — Thosmamis bank TXT format as-is
- [x] Tests: profile uniqueness + permission negatives + tenant isolation; EOM preview excludes existing salaries; generate errors on duplicates; deductions match `calculate_deductions()`; Finance-only generate/TXT; mixed-currency generate rejected; TXT validation 400s; PDF content-type or 503
- [x] Docs: this kit + `README.md` tracker row

## Explicitly out of scope (not forgotten)
- Leave-request UI (Module 1 Phase E, already in `apps.finance`)
- Invoice aging top-debtors / InvoicePreviewView
- Module 2 Client 360 payroll widgets
- Thosmamis `_THREE_NAME_EMAILS` bank-export special-case list (another tenant's staff emails — not ported; beneficiary name uses `User.display_name`)

---

## Verification checklist (this pass, 2026-08-11)

- [x] Re-checked `git remote -v` for `thosmamis_backend` — confirmed `thosmalogistics/thosmamis_backend`, the correct repo (see program-wide `memory.md` note on the wrong-repo incident earlier this session)
- [x] Read `salary.py` (604 lines), `invoice.py` (538 lines), `salary_bulk_payment.py` (110 lines) in full, not skimmed
- [x] Spot-checked Freightbase's existing `apps/finance` state directly (`invoice.py`, `payment.py`, `views/invoices.py`, `views/payments.py`) before writing any "current state" claim
- [x] Checked upstream dependency (Module 1: Branch, role permission classes) by reading `apps/branches/models/branch.py` and `apps/core/permissions.py` directly, not trusting their tracker cells
- [x] Logged this verification pass in `memory.md`

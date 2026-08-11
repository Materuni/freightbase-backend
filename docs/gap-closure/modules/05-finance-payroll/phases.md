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
**Status:** Not started
**Depends on:** Phase A (this module)

- [ ] `Loan` model — 4-stage approval (guarantor → HOD → accountant → management); **guarantor stage is a per-instance FK check (`loan.guarantor == request.user`), not a role-permission class**
- [ ] `LoanPayment` model
- [ ] `AdvanceSalaryRequest` model — MD-only (Owner/Admin-tier) approval
- [ ] `Fine` model (HR/disciplinary fine — distinct from `fleet.VehicleFine`, different domain)
- [ ] `DeductionPayment` model — decide GenericForeignKey (Loan/Fine) vs. explicit FKs before implementing, don't default to copying Thosmamis's GFK without checking whether Freightbase's two-target case is simpler as explicit FKs
- [ ] Wire `Salary.calculate_deductions()`/payment-time deduction side effects for real (`Salary.deductions` stops being a manual-entry-only field)
- [ ] Tests: full 4-stage loan approval chain including guarantor-scoped authorization test (a non-guarantor HOD attempting the guarantor stage must be rejected), deduction auto-calculation correctness, cross-tenant isolation
- [ ] Docs updated; `README.md` tracker row updated

## Phase C — Salary estimate / employee self-service
**Status:** Not started
**Depends on:** Phase B (needs real loans/fines/advances to estimate against)

- [ ] `User.get_salary_estimate()`-equivalent (net of active deductions, without creating a `Salary` record)
- [ ] Self-service list views: an employee's own salaries/loans (`MySalariesView`/`MyLoansView`-equivalent), scoped to `request.user` regardless of role
- [ ] Tests: self-service scoping (employee A cannot see employee B's records via these endpoints even though both are tenant members)
- [ ] Docs updated; `README.md` tracker row updated

## Explicitly out of scope (not forgotten — see `prd.md` §2 and `rules.md`)
- `ProjectedEndOfMonthView`/`...PreviewView`/`GenerateSalariesFromProjectedView` — separate payroll-batch-generation subsystem, own phase or follow-on if requested
- `SalaryBulkExportTxtView` — bank export file format is unconfirmable without a sample from the business
- `Salary.process_deductions()` — appears superseded by `_apply_payment_deduction_side_effects()`; confirm genuinely dead before Phase B decides whether to port anything from it

---

## Verification checklist (this pass, 2026-08-11)

- [x] Re-checked `git remote -v` for `thosmamis_backend` — confirmed `thosmalogistics/thosmamis_backend`, the correct repo (see program-wide `memory.md` note on the wrong-repo incident earlier this session)
- [x] Read `salary.py` (604 lines), `invoice.py` (538 lines), `salary_bulk_payment.py` (110 lines) in full, not skimmed
- [x] Spot-checked Freightbase's existing `apps/finance` state directly (`invoice.py`, `payment.py`, `views/invoices.py`, `views/payments.py`) before writing any "current state" claim
- [x] Checked upstream dependency (Module 1: Branch, role permission classes) by reading `apps/branches/models/branch.py` and `apps/core/permissions.py` directly, not trusting their tracker cells
- [x] Logged this verification pass in `memory.md`

# Module 5: Finance (Payroll / HR-Finance) — Module-Specific Rules

## A note on the reference repo

Re-verification for this module was done entirely against the confirmed-correct `thosmamis_backend` repo (see the program-wide `../../README.md` cross-module findings and Module 3/4's `rules.md` for the earlier wrong-repo incident this session). No re-verification for Module 5 was ever performed against the stale `thosma-mis` sibling — this module's docs do not need the same "redone against the correct repo" correction Module 3/4 needed.

## Sequencing rules specific to this module

Do not begin Phase B until Phase A is fully committed. Phase B's deduction wiring (`Salary.calculate_deductions()`) directly edits `Salary.process_payment()`'s call path built in Phase A — building it against a moving target risks the kind of silent regression this program has already hit once (see Module 3's migration-seeding bug).

Do not wire any loan/fine/advance deduction logic into `Salary` during Phase A. `deductions` stays a plain manually-entered `DecimalField` until Phase B's models exist — a nullable/manual field needs no data migration to later become auto-calculated (the field's shape doesn't change, only what populates it), so there is no cost to deferring, and building fake wiring against models that don't exist yet is exactly the kind of premature abstraction this program's own `RULES.md` and `CLAUDE.md` both warn against.

## Decision: kept `Invoice.clearance_file`/`Invoice.trip` dual-FK, not Thosmamis's GenericForeignKey

Thosmamis's `Invoice.content_type`/`object_id` GFK is `limit_choices_to={'model__in': ('transportationtrip',)}` — in practice a single-target relation dressed as generic. Freightbase already has two real, already-built invoice sources (`ClearanceFile`, `Trip`) with dedicated FKs already referenced elsewhere in the codebase (`apps/cash/models/request.py`). Switching to a GFK now would be a strictly worse fit for a known two-target case, and would break existing FK references for no benefit. See `architecture.md` §2.

## Decision: `Payment` extended in place, no new `InvoicePayment` model

Thosmamis has a separate `InvoicePayment` model; Freightbase's existing `Payment` model already has the identical shape (invoice FK, amount, payment_date, method, reference) and is already referenced by the existing `record_payment` view action and serializer. Renaming or duplicating it into a new `InvoicePayment` would be churn with no behavioral difference — extended in place with one new field (`notes`) instead.

## Decision: `Salary.process_payment()` takes an explicit `branch` argument

Thosmamis resolves the paying branch via `processed_by_user.get_primary_branch()`. Freightbase's `User` model has no equivalent "primary branch" concept — every other payment-processing method already built in this program (`VehicleFine.process_payment`, `CashRequest.process_payment`) takes `branch` as an explicit caller-supplied argument. Matched that existing convention rather than inventing a new user-branch lookup this module doesn't otherwise need.

## Decision: `DeductionPayment` is a plain FK to `Fine`, not a GenericForeignKey to Loan+Fine

Thosmamis declares `DeductionPayment.content_type`/`object_id` as a GFK limited to `('loan', 'fine')`. Grepping every `DeductionPayment(...)` call site in `thosmamis_backend` (`salary.py`'s two deduction-application methods, the only creators) shows it is only ever created for Fine — Loan deductions always go through the dedicated `LoanPayment` model instead. A plain FK to `Fine` is a strict simplification of an already Fine-only-in-practice model, not a reduction in scope. See `phases.md`.

## Decision: loan approval-chain role checks live in the view, not the model

`Loan.approve_at_level()` enforces workflow rules (sequencing, already-decided guards) and the guarantor identity check (a pure data comparison — no Membership/tenant lookup needed), but does **not** check whether the calling user actually holds the HOD/Accountant/Management role for the other three levels. That check happens in `LoanViewSet.approve` via `apps.finance.permissions.is_hod`/`is_accountant`/`is_management`. This diverges from Thosmamis, whose `LoanApprovalSerializer.save()` bundles both the permission check and the state transition together — but it matches this codebase's own established split (`Salary.approve()`, `VehicleFine.process_payment()`, etc. all trust their caller has already authorized the action via `permission_classes`/an inline view-level check). Kept consistent rather than reintroducing Thosmamis's layering for one model only.

## A real bug found and fixed, not ported

Thosmamis's `Salary._apply_payment_deduction_side_effects()` guards against double-deducting a loan/fine on a second call by checking `payment_date__year=year, payment_date__month=month` — but `payment_date` there is `timezone.now().date()` (today, when the deduction actually runs), while `year`/`month` are the *salary's* month/year. Unless payroll happens to be processed in the exact calendar month it's for, the guard compares the wrong dates and never matches, so a second call (e.g. a retried request) creates a duplicate `LoanPayment`/`DeductionPayment` and double-deducts the employee. Confirmed by reading the code directly and reproducing it in a test before fixing (`test_payment_side_effects_are_idempotent_on_second_call`, `apps/finance/tests/test_salary_deductions.py`). Fixed here by matching on the salary reference itself instead of a date range that was never actually the deduplication key that mattered. Documented per `RULES.md` §7 (live code is the source of truth) and this program's standing practice of fixing genuine money-correctness bugs rather than faithfully reproducing them.

## Tenant-configuration decisions already made for this module

- Currency set is TZS/USD/ZMW, the same fixed set confirmed with the business for Module 1 (`branches.Branch.CURRENCY_BALANCE_FIELD_MAP`) — not re-litigated per module.
- No per-tenant configurable "approval levels" system for salary/invoice approval (Thosmamis's `SystemConfiguration.approval_levels`, read via `salary_views.py:449-456`) — single-tier `IsOwnerOrHOD` gate, matching Module 8's own simplification for cash-request approvals.
- Bank bulk-export file format (`SalaryBulkExportTxtView`) remains explicitly unconfirmed — do not guess a format from Thosmamis's own implementation, since that format is tied to a specific bank's upload spec that may not match any Freightbase tenant's actual bank.

## Exceptions to the default testing/verification rules

None. Every action that debits/credits a real branch balance gets a real-balance-change assertion (not just a status-flag check), a concurrency test where the action is retry-looped (`Invoice._next_invoice_number()`), and a cross-tenant isolation test — same as every other money-movement feature in this program.

## Decision: `Salary.estimate_deductions_for()` computes real deductions, unlike Thosmamis's own stub

Thosmamis's `User.salary_estimate()` (`accounts/models/user.py:460-499`) has every loan/fine/advance deduction line commented out with "Note: This will be implemented when Finance module is created" — despite the Finance module existing and working elsewhere in the same live codebase. Confirmed by reading the method directly, not assumed from a doc. Freightbase's Phase B models make the real calculation a one-line reuse of `Salary.calculate_deductions()` on an unsaved instance, so it was wired for real rather than porting the stub. This is a genuine improvement over Thosmamis's own current behavior, not a guess at what it "should" do — flagged here per `RULES.md` §7 so nobody re-reads Thosmamis's live code later, sees the stub, and assumes Freightbase's version is over-built.

## Decision: `PayrollProfile` lives in `apps.finance`, not on `User`/`Membership`

Thosmamis stores `base_salary` / `payment_method` / `account_number` on `User`. Freightbase's `User` and `Membership` are shared-schema (`SHARED_APPS`). Putting compensation there would leak one tenant's pay data into another if a person belongs to two workspaces. A tenant-scoped OneToOne in `apps.finance` is the correct isolation boundary.

## Decision: projected EOM uses `Salary.calculate_deductions()`, not Thosmamis's EOM helper

Thosmamis's `_build_projected_eom_data` filters loans by `payment_status='Paid'` and repayment status but **omits** `final_approval_status='Final_approval'`. `Salary.calculate_deductions()` (already ported, already tested) requires it. Generating from the EOM helper would recreate that inconsistency. Preview and generate call the salary method on an unsaved instance; `loan_deductions[]` is extra breakdown from the same loan queryset.

## Decision: bank TXT format is ported as-is; Thosma staff-email name overrides are not

`SalaryBulkExportTxtView` header, `3,3` bank/branch columns, TZS integer rounding, and validation (unpaid, same month/year, bank method, account number) are ported. `_THREE_NAME_EMAILS` is a hardcoded list of `@thosma.co.tz` addresses — another company's staff, not a format rule. Beneficiary name uses `User.display_name` uppercased.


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

## Tenant-configuration decisions already made for this module

- Currency set is TZS/USD/ZMW, the same fixed set confirmed with the business for Module 1 (`branches.Branch.CURRENCY_BALANCE_FIELD_MAP`) — not re-litigated per module.
- No per-tenant configurable "approval levels" system for salary/invoice approval (Thosmamis's `SystemConfiguration.approval_levels`, read via `salary_views.py:449-456`) — single-tier `IsOwnerOrHOD` gate, matching Module 8's own simplification for cash-request approvals.
- Bank bulk-export file format (`SalaryBulkExportTxtView`) remains explicitly unconfirmed — do not guess a format from Thosmamis's own implementation, since that format is tied to a specific bank's upload spec that may not match any Freightbase tenant's actual bank.

## Exceptions to the default testing/verification rules

None. Every action that debits/credits a real branch balance gets a real-balance-change assertion (not just a status-flag check), a concurrency test where the action is retry-looped (`Invoice._next_invoice_number()`), and a cross-tenant isolation test — same as every other money-movement feature in this program.

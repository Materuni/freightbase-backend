# Module 8: Cash Management — Memory Log

> Dated, append-only running log. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### 2026-08-16 — CI regression fix: `withdraw_request()` silently dropped `approval_notes`

**Who/what:** agent, responding to a GitHub Actions CI failure report (`apps/cash/tests/test_withdraw.py::test_creator_can_withdraw_pending_request`), not a scheduled phase pass. `withdraw_request()`/`withdraw` action were added after Phase B closed (commit `a62e634`, "Continue with improvements"), so this wasn't covered by Phase B's own gate.

**Root cause:** `CashRequest.withdraw_request()` sets `self.approval_notes = reason or "Canceled by requester."` then calls `self.suspend(changed_by=withdrawn_by)`. `StatusModel.suspend()` (`apps/core/models/status.py`) calls `_set_status()`, which saves with a hardcoded `update_fields=["status", "status_changed_at", "status_changed_by"]` — `approval_notes` was never in that list, so the in-memory assignment never reached the database. `cr.refresh_from_db()` in the test read back `''`, the field's default. Not a test bug — the withdraw reason really was being discarded in production too.

**Fix:** `StatusModel.suspend()` gained an optional `extra_fields=None` param (mirroring the pattern `soft_delete()` already used for `deleted_at`), passed through to `_set_status()`'s existing `extra_fields` mechanism. `withdraw_request()` now calls `self.suspend(changed_by=withdrawn_by, extra_fields=["approval_notes"])`. Backward compatible: `extra_fields` defaults to `None`, so every other `.suspend()` call in the codebase (checked — only one other call site, a bare `dest.suspend()` in `apps/branches/tests/test_transaction.py`) is unaffected.

**Verification:** `apps/cash` + `apps/branches` full suites (73 tests, includes every `StatusModel` subclass that matters here) — 73 passed, 0 regressions, run against real Postgres/django-tenants (sqlite isn't viable for this schema-per-tenant setup). Did not re-run the full ~2h, 462-test suite (env doesn't support a run that long); `--collect-only` across the whole repo confirmed no import/collection breakage from the change.

**Not treated as a phase reopen:** Module 8's tracker/`prd.md` status is unchanged — this is a point fix to code added after the module's phases already closed, not new phase work.

---

### 2026-08-09 — Phase B (payments & bulk operations) implemented — Module 8 now complete

**Who/what:** agent, same session, immediately following the re-verification finding below.

**What was built:**
- Module 1 addendum: `BranchTransaction` gained `reversal` to `TRANSACTION_TYPES`, plus `is_reversal` and `reversed_by` fields (the double-reversal guard) — see Module 1's own `memory.md` if it needs a matching entry; recorded here since it was driven entirely by this module's needs.
- `apps/cash/models/request.py`: `CashRequest.cancel_payment()` (reverses every unreversed `expense`/`external_payment` transaction tied to the request, credits the branch back for the `expense` ones, resets `amount_paid`/`transaction_charges`/`payment_status`), `bulk_payment_batch` FK.
- `apps/cash/models/bulk_payment.py`: `BulkPaymentBatch` with `pay()` (classmethod) and `cancel()` — both thin orchestration over the already-correct `process_payment()`/`cancel_payment()`, not reimplementations.
- `apps/cash/views/request.py`: `validate_payment`, `cancel`, `bulk_pay`, `stats` actions; `_resolve_authorized_branch()` factored out since `pay` and `bulk_pay` both needed the same branch-lookup-plus-authorization check.
- `apps/cash/views/bulk_payment.py`: `BulkPaymentBatchViewSet` (read + `cancel` action) — its own resource, not nested under `cash-requests` (see `design.md` §3c for why the originally-sketched nested path doesn't fit).
- `apps/cash/tests/test_bulk_payment.py`: 15 tests — the core regression proof (bulk-pay actually debits every request's principal, not just shared charges), shared-charges-as-separate-debit, bank-method-skips-branch, atomic all-or-nothing under mid-batch insufficient balance, mismatched-currency/unapproved-request rejection, permission denial (regular staff, Owner-non-bank-preferred), single and bulk cancellation (including double-cancel rejection), validate-payment advisory correctness, stats aggregation.

**Local environment note, not a design decision**: the first concurrency-style test run after this phase's migrations hit `psycopg2.errors.OutOfMemory: out of shared memory (increase max_locks_per_transaction)` at test teardown — the growing number of tables now in this schema pushed a `TRUNCATE ... CASCADE` past Postgres's default lock-table size for a single transaction. Not a code bug (the test body itself passed both before and after). Fixed by raising this local Postgres instance's `max_locks_per_transaction` from 64 to 256 (`ALTER SYSTEM SET ...` + restart) — a one-time local dev-environment tuning step, not something future `transaction=True` tests need to work around in code. Worth remembering if it recurs on a different machine: it'll keep growing as more modules add tenant-app tables with FKs to shared-schema models.

**Verification:** Full suite — 96 passed (81 from Phases 0/A/C + 15 new), 0 regressions. This clears every item in `prd.md` §4's cumulative acceptance criteria — Module 8 is now fully complete across all four phases (0, A, B, C).

**Next steps:** Module 8 is done. Per the earlier phasing notes, natural next work is either Module 1 Phase D (Department/JobCategory + fuller auth — independently unblocked since Phase A landed) or starting a new module's re-verification pass.

---

### 2026-08-09 — Phase B re-verification finding: Thosmamis's bulk payment never debits the principal, and its own cancellation would crash

**Who/what:** agent, re-verification pass before starting Phase B, same session as Phases 0/A/C.

**Git log check:** No commits touching `apps/cash_management` (Thosmamis) or `apps/cash` (Freightbase) since the last check. Nothing to re-read for drift.

**What was found — a third real bug in the source system, not a doc error:** Read `BulkPaymentView.post()` (`apps/cash_management/views/cash_request_views.py:664-796`) and `BulkPaymentBatch.cancel_bulk_payment()` (`apps/cash_management/models/bulk_payment.py`) in full.

1. **The forward bulk-pay path never debits the branch for the principal amount.** It checks `cashier_branch.has_sufficient_balance(currency, total_amount + total_charges)` up front, then loops over every `CashRequest` in the batch setting `payment_status='Paid'`, `amount_paid=...`, `branch=cashier_branch` — and never once decrements `cashier_branch.balance_<currency>` for any individual request's amount. The *only* balance write in the whole method is for `total_charges` (and only `if total_charges > 0`). A bulk payment of, say, 10 requests totalling 5,000,000 TZS marks all 10 "Paid" while the branch's actual stored balance drops by nothing (or only by whatever shared charge was set, which could be zero). This is the exact failure mode Module 8's `prd.md` §1 was written about — money marked moved that never actually moved — present in the bulk path specifically, even though the single-payment path (ported correctly in Phase 0) gets this right.
2. **Its own cancellation would crash on real use, not just silently no-op.** `cancel_bulk_payment()` calls `req.cancel_payment(...)` per request, which looks up `BranchTransaction.objects.filter(content_type=..., object_id=req.id, transaction_type__in=['expense','external_payment'], is_reversal=False)` and raises `ValueError('No payment transactions found to reverse')` if that queryset is empty. Since the forward bulk-pay path (finding 1) never creates a per-request `expense`/`external_payment` `BranchTransaction` — only one aggregate row for the batch's shared charges, linked to the *batch* via `content_type`, not to any individual request — that per-request lookup always comes back empty. Every call to `cancel_bulk_payment()` would raise on its first iteration.
3. **`design.md`'s description of `/cash-requests/<id>/cancel/` doesn't match the real endpoint.** The doc says "Cancel a request not yet paid," gated "owner or admin." The actual `CashRequestCancelView` (line 990) does the opposite: it reverses an *already-paid* request's payment (full, via `cancel_payment()`, or a single tranche via `cancel_single_payment()`), gated by `can_be_processed_by()` — the same permission as paying, not an owner/admin check. Corrected in `design.md` §1.

**Decision:** Freightbase's bulk-pay will not reproduce either bug. It reuses the already-correct, already-tested `CashRequest.process_payment()` (Phase 0) once per request inside one outer `transaction.atomic()` block — so each request's principal is genuinely debited, under the same row-lock guarantees as single payment, and a failure partway through the batch rolls back everything already applied (design.md §5's edge case, now actually enforced rather than assumed). Bulk-cancel reverses what was actually created, because the forward path actually creates it. The single-request `/cancel/` endpoint is built to match the real, working Thosmamis semantics (reverses a payment, gated the same as paying) — not the stale description that was in this doc.

**Also confirmed real and reusable as-is**: `CashRequestPaymentValidationView` (line 838) — a GET, no-mutation, advisory pre-check that tells the caller whether a planned payment would succeed given optional query params, without actually paying. Internally consistent, no broken references. Ported as `validate-payment`. `CashRequestStatsView` (line 1151) — real and working, but keyed on Thosmamis's single `request_type` field; Freightbase has no equivalent single field (it has four independent classification booleans from Phase 0), so the stats breakdown is adapted to group by those flags instead, not ported field-for-field.

---

### 2026-08-09 — Phase C (deposit depth) implemented

**Who/what:** agent, same session, picked up after Phase A (Phase C has no dependency on Phase A/0, so this was just next in the doc, not blocked-then-unblocked).

**What was found while re-reading `apps/cash/serializers/container_deposit.py` for this phase:** `deposit_status` was a plain writable field on `ContainerDepositSerializer` — meaning `PATCH /container-deposits/<id>/` could already change it directly, with zero history logging, before this phase existed. Building `ContainerDepositStatusHistory` without closing that would have produced an audit trail with a silent hole in it — logged for the two blessed action endpoints (`refund`, and now `rollover`), completely bypassable via a plain PATCH. Same shape as the Branch-balance issue from Phase B (Module 1): a second, ungated way to reach the same state. Closed it the same way — made `deposit_status` read-only on the serializer, routed every legitimate transition through one method (`ContainerDeposit.set_status()`) that always logs history.

**What was built:**
- `apps/cash/models/deposit_history.py`: `ContainerDepositStatusHistory`.
- `apps/cash/models/deposit_rollover.py`: `DepositRollOver` (`container_deposit` → `clearance_file`, matching Thosmamis's real model — this doc's data model table originally described it looser, as "rolled_to (new deposit or period)"; corrected, since that description didn't match any actual working code).
- `apps/cash/models/container_deposit.py`: `set_status()` (the single choke point, logs history), `mark_refunded()`/`roll_over()` reworked to go through it.
- `apps/cash/views/container_deposit.py`: new `set_status` (generic transition) and `history` actions; `refund`/`rollover` reworked to pass `changed_by`/notes through; `rollover` now requires a `clearance_file`.
- `apps/cash/tests/test_deposit.py`: 7 tests — history recorded correctly on `set_status`/`refund`/`rollover`, invalid-status rejection, the direct-PATCH-bypass-is-closed test, history ordering, rollover requires a clearance file.

**Verification:** Full suite — 81 passed (74 from Phases 0+A + 7 new), 0 regressions.

**Next steps:** Module 8's only remaining phase is B (bulk payment + cancellation) — depends on both Phase 0 (real debit) and Phase A (real approval gating), both now in place. This is the last phase before the module's cumulative acceptance criteria (`prd.md` §4) can be fully checked off.

---

### 2026-08-09 — Phase A (multi-level approval) implemented

**Who/what:** agent, same session, immediately following the re-verification finding below.

**What was built:**
- `apps/cash/models/system_config.py`: `CashSystemConfiguration` (tenant-scoped singleton, no tenant FK needed — schema isolation gives it for free).
- `apps/cash/models/request_approval.py`: `RequestApproval` (created at decision time, not pre-created Pending).
- `apps/cash/models/request.py`: `required_approval_levels` (snapshotted in `save()` on creation), `next_required_level()`, `record_approval_decision()`; `approve()`/`reject()` reworked as thin wrappers so existing call sites (`seed_demo.py`, this module's own tests) kept working unchanged.
- `apps/cash/permissions.py`: `can_approve_at_level()`, `is_eligible_approver()`.
- `apps/cash/views/request.py`: `approve`/`reject` reworked level-aware (replacing the flat `_is_admin` gate entirely — that helper function is now unused and removed), `by_approver` action added.
- `apps/cash/views/system_config.py`: `CashSystemConfigurationView` (`GET /cash-config/` any tenant member, `PATCH` Owner/Admin/HOD via `IsOwnerOrHOD`).
- `apps/tenants/management/commands/provision_tenant.py`: seeds a default `CashSystemConfiguration` row at provisioning time (belt-and-suspenders — `get_or_create_default()` already guarantees one exists lazily regardless).
- **Fixed a regression from Phase 0**: `seed_demo.py` still called the deleted `cr.record_payment(...)`. Not caught by the automated suite (`seed_demo` isn't test-covered) — caught by re-reading the file while touching `apps/cash` again for Phase A. Replaced with `process_payment()`, and added a demo `Branch` + `BranchAuthorization` to the seed data since none existed before Phase 0 either. Worth remembering: a deleted model method can break call sites the test suite doesn't reach, and management commands are exactly that blind spot.
- `apps/cash/tests/test_approval.py`: 11 tests — single-level regression guard, two-level in-order enforcement, wrong-role denial at each level, reject-halts-chain, threshold-based level count, Owner-always-eligible, the mid-flight-reconfiguration snapshot test, payment-gated-on-full-approval, by-approver queue correctness, config view permission split.

**Decisions made this phase** (beyond the two already recorded in the re-verification finding — per-level roles now genuinely enforced, `payment_processor_role` dropped):
- **`RequestApproval` created at decision time**, not as a `Pending` placeholder mutated later. Thosmamis's `create_approval_step()` → `.approve()`/`.reject()` two-step existed partly for its own broken multi-field views' sake; a single HTTP call naturally produces one completed decision, so there's no intermediate state worth representing as a separate row.
- **`next_required_level()` as the single source of truth**, called by both the approve/reject actions and the by-approver queue — avoids two independently-maintained "what's next" computations drifting apart.

**Verification:** Full suite — 74 passed (63 from Phase 0 + 11 new), 0 regressions.

**Next steps:** Phase B (bulk payment) now genuinely depends on real approval-gating (this phase) and real fund validation (Phase 0) — both are in place. Phase C (deposit depth) remains fully independent.

---

### 2026-08-09 — Phase A re-verification finding: Thosmamis's multi-level-approval views are broken

**Who/what:** agent, re-verification pass (RULES.md §1) before starting Phase A, continuing the same session as Phase 0.

**What was found — a real, significant one, not a "still accurate" checkbox:** `apps/cash_management/views/request_approval_views.py` and `serializers/request_approval_serializers.py` reference `RequestApproval` fields that don't exist on the actual model (`apps/cash_management/models/request_approval.py`): `delegated_to`, `delegation_reason`, `priority`, `is_required`, `rejection_reason`, `status`, plus `cash_request.title` (no `title` field on `CashRequest` either) and `request_approval.delegate()` (no such method). `RequestApprovalListCreateView.get_queryset()` calls `.select_related('delegated_to')` unconditionally — that alone would raise `FieldError` the instant this endpoint is hit, before any request-specific logic even runs. These views/serializers are dead code: routed (`request-approvals/` is in `urls.py`), admin-registered, fully written — and non-functional. This is exactly the "looks done, isn't" pattern the whole gap-closure program exists to catch, this time inside the *source* system being ported from, not just inside Freightbase.

**What's actually real and usable as reference**, verified by reading it directly rather than trusting the broken views around it:
- `RequestApproval.approve()`/`.reject()` (model methods) — internally consistent, use only real fields.
- `SystemConfiguration.get_required_approvals(amount)` — real, used by `can_be_approved_by()`.
- `CashRequest.can_be_approved_by(user)` → `User.can_approve_requests(system_config, next_approval_level)` — real, working eligibility logic: superuser/MD always eligible; single-level config → Head-of-Finance only; two-level config → level 1 = any HOD, level 2 = Head-of-Finance only.

**A second finding inside that working logic**: `SystemConfiguration.first_level_approver_role`/`second_level_approver_role` (free-text fields, e.g. `'HOD'`/`'MD'`) are stored, serialized, and shown in `get_approval_workflow()`'s descriptive text — but **never actually consulted** by `can_approve_requests()`, which hardcodes "level 1 = any HOD, level 2 = Head-of-Finance" regardless of what those fields say. They're decorative, not enforced, in the live system.

**Decision:** Freightbase's `CashSystemConfiguration` will make the per-level approver role **genuinely enforced**, not decorative — this is exactly what `rules.md` already called "the clearest case in the whole gap-closure program of 'port this as configurable, don't hardcode it,'" and it turns out Thosmamis's own version never delivered on that despite having the fields for it. Not a divergence from what was promised — the fulfillment of it. `approval_levels` (1 or 2) stays a straight port of Thosmamis's real, working scope (not a fully generic N-level system, since that's genuinely all Thosmamis ever built and enforced). `payment_processor_role` is dropped from the config entirely: Phase 0 already implements a fixed, business-confirmed payment-eligibility rule (Owner/bank-preferred-only, Finance/any), and Thosmamis's own `payment_processor_role` field was equally vestigial (stored, never read by `can_process_payments()`) — porting a second unused field would just be adding more decoration.

---

### 2026-08-09 — Phase 0 (branch-backed fund validation) implemented

**Who/what:** agent, same session as the re-verification pass below (which happened first — see that entry for the git-log check, dependency confirmation, and the two doc corrections it produced).

**What was built:**
- `apps/cash/models/request.py`: `CashRequest.branch`/`vehicle` FKs, `is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request` flags, `transaction_charges` field, `process_payment()` (replaces `record_payment()` entirely).
- `apps/cash/permissions.py`: `can_process_payment()`.
- `apps/cash/views/request.py`: `pay` action replacing `record_payment`.
- `apps/cash/serializers/request.py`: new fields exposed, `branch`/`transaction_charges`/etc. read-only (set only by `process_payment()`).
- Module 1 addendum (see Module 1's `memory.md`): `BranchTransaction` gained `expense`/`external_payment` types and a generic `source` relation, needed for this phase — documented there, not duplicated here.
- `apps/branches/exceptions.py`: `InsufficientBalance` now carries `.available`/`.required` from the locked read, so the structured error response doesn't need a second query.
- `apps/cash/tests/test_payment.py`: 13 tests — successful cash/bank payment, transaction-charges-included-in-debit, structured insufficient-funds rejection, Owner-bank-preferred-only (positive + negative), Finance-can-pay-any-method, regular-staff-denied, finance-user-without-branch-authorization-denied (proving the two permission checks are independent), not-approved/already-paid rejection, cross-tenant branch isolation, and one real multi-threaded concurrency test (two cash requests racing to pay from the same branch).

**Decisions made this phase** (beyond the two already recorded in the re-verification entry — branch-lock fix and explicit-branch-not-auto-picked):
- **`record_payment()` deleted outright, not deprecated.** It never checked anything — keeping it reachable (even marked deprecated) would leave a second, still-broken way to mark a request paid sitting in the codebase. `RULES.md`'s whole premise is that exactly this kind of leftover is how gaps hide.
- **Generic `source` link on `BranchTransaction`, not a direct FK from Module 1 to `CashRequest`.** Recorded in full in Module 1's `memory.md` — the short version: a foundation module's model must not import a later module's model.
- **`InsufficientBalance` gained `.available`/`.required` attributes.** Small, backward-compatible addition to Module 1's exception (existing `pytest.raises(InsufficientBalance)` assertions in Module 1's own tests still pass unchanged) — needed so the structured error response can use the *locked* read's numbers, not a second unlocked query that could itself be stale by the time it runs.

**Verification:** Full suite — 63 passed (50 from Module 1 Phases A–C + 13 new), 0 regressions.

**Next steps:** Phase A (multi-level approval) and Phase C (deposit depth) are both independently unblocked now (Phase A only needed Module 1's role layer; Phase C needs nothing above). Phase B (bulk payment) depends on Phase A's `approval_status` gating being real, not just this phase's payment mechanics.

---

### 2026-08-09 — Phase 0 re-verification pass (RULES.md §1) — before any code written

**Who/what:** agent, continuing the same session that just closed Module 1 Phases A/B/C.

**Dependency chain confirmed (RULES.md §1 item 4):** Read Module 1's `memory.md` directly, not its tracker cell. Phase A (role layer): `Membership.archetype`, `User.is_md/is_hod/is_finance/is_head_of_finance(tenant)`, `IsOwnerOrHOD`/`IsFinance`/`IsHeadOfFinance` — landed, 26 tests, committed (`9845748`). Phase B (Branch model): `apps.branches`, `Branch`, `BranchAuthorization`, `can_operate_in_branch`/`get_accessible_branches` — landed, 12 tests. Phase C (BranchTransaction ledger): deposit/transfer creation, Finance-HOD-only locked approval, paired transfer_in — landed, 12 tests including two real concurrent-thread races. Full suite 50/50 at last commit (`22b6531`, branch `code-migrations`). Both hard-blocking dependencies are genuinely satisfied, not just marked done.

**Git log check:** No commits touching `apps/cash_management` (Thosmamis) or `apps/cash` (Freightbase) since the 2026-08-09 audit — nothing to re-read for drift there.

**Spot-check — and a real correction, not just "still accurate":** Read Thosmamis's actual payment path in full: `apps/cash_management/views/cash_request_views.py::CashRequestPaymentView`, `apps/cash_management/models/cash_request.py::process_payment`, and the shared helpers in `apps/accounts/mixins.py` (`create_branch_transaction`, `_verify_sufficient_balance`, `_create_payment_transaction`). Two things this module's own `architecture.md`/`design.md` had wrong, now corrected in both files:

1. **No row lock exists in Thosmamis's live payment path.** The docs claimed `select_for_update`, "same lock pattern as Module 1's transfer approval." The actual code only wraps the debit in `db_transaction.atomic()` (all-or-nothing rollback, not concurrency serialization) — `_verify_sufficient_balance` and the balance write in `_create_payment_transaction` are a plain read-then-write with nothing locking the row in between. This is a genuine latent race in the *source* system (two concurrent payments against the same branch could both pass the sufficiency check against the same stale balance), not a doc typo. `design.md` §6 already said to reuse Module 1's debit helper rather than reimplementing the write — that instruction happens to fix this automatically, since Module 1's helper is lock-safe. Fixing it here rather than filing a follow-up, per `RULES.md` §7.
2. **`CashRequest.branch` is not a pre-assigned field — it's set to the payer's "first authorized branch" at payment time**, per its own docstring and `get_primary_branch()`'s literal implementation (`self.authorized_branches.filter(status='Active').first()`). Not a deliberate choice, just whichever authorized branch sorts first. Decided to require the branch explicitly on Freightbase's payment request instead (validated via `can_operate_in_branch`) rather than porting the implicit "first branch" behavior — a user managing several branches has no guarantee "first" is the one they mean, and Freightbase has no reason to inherit that ambiguity. See `design.md` §3.

**Resolved:** Asked the user directly whether the MD-bank-preferred-only restriction is a real Kezmak-wide policy. Answer: yes, port it — mapped to Freightbase's `owner` role (Owner may only pay bank-preferred requests; Finance archetype/Cashier-equivalent/platform admin may pay any method). Implemented in Phase 0 below.

---

### 2026-08-09 — Initial deep audit + centrality finding + 6-file kit built

**Who/what:** agent deep-audit pass (models + views + the actual payment code path, prompted specifically by the user asking "have you realized cash request management controls office/file/trip expenses?"), followed by conversion into the 6-file structure.

**What was checked:**
- Thosmamis: `apps/cash_management/models/cash_request.py` (FKs to trip, clearance_file, vehicle, service_provider, branch; classification flags; GenericForeignKey), `apps/cash_management/views/cash_request_views.py` — `CashRequestPaymentView` read in full (lines ~551-665+): branch balance re-validated immediately before processing, debit = payment + transaction_charges, structured `INSUFFICIENT_FUNDS` error with `max_payable_amount`, role-based payment-method rule, `cash_request.process_payment()` call.
- Freightbase: `apps/cash/models/request.py` — `CashRequest.record_payment()` read in full: no branch FK, no balance check, just an amount_paid increment.
- Cross-referenced Module 4's `TransportationExpense` — confirmed it links 1:1 to a CashRequest rather than implementing its own payment.

**What was found:**
- This module was initially treated as a peer of the other 12 modules in the first audit pass. It is not — it's the funding chokepoint essentially every expense in the platform routes through. This was missed in the first pass and only surfaced when the user directly asked the centrality question.
- The gap here isn't "some fields are missing" — the module's actual core function (validating and moving real money) doesn't exist. Everything that does exist (CRUD, single-level approve/reject) is a shell around a payment method that doesn't check whether the money is there.
- This gap is structurally identical to and inseparable from Module 1's missing Branch model — neither module's fund-validation work is meaningful without the other.

**Decisions made:**
- Elevated this module's priority and explicitly re-sequenced the README's phasing to couple this module's Phase 0 with Module 1's Branch phase, rather than treating this as an independent "fast win."
- Structured this module's own phases so Phase 0 (fund validation) is gated on Module 1 Phase B/C actually landing, verified via Module 1's memory.md, not just its tracker cell — this is the concrete mechanism enforcing the coupling rather than just noting it in prose.

**Next steps / open questions:**
- Confirm with the business whether the "MD can only pay bank-preferred requests" rule is a universal policy or Thosmamis-specific before porting verbatim (see `design.md` §3).
- Once Module 1's Branch model lands, re-verify this module's assumptions before starting Phase 0 — per `RULES.md` §1, don't trust this doc blindly if significant time has passed.
- Confirm approval-level configuration's interaction with in-flight requests (snapshot-at-creation decision in `phases.md` Phase A) against actual business expectations before building it.

---

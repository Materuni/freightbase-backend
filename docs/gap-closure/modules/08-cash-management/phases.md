# Module 8: Cash Management — Phases

## Verification checklist (completed before Phase 0 — see RULES.md §1)

- [x] Deep audit pass 2026-08-09: models + views + the actual payment code path read directly in both repos
- [x] Re-check `git log` for both repos before Phase 0 actually starts, if implementation begins more than ~2 weeks after 2026-08-09 — same-day start; re-checked anyway, no commits touching `apps/cash_management` or `apps/cash` since the audit.
- [x] Confirm Module 1 Phase B/C (Branch model + ledger) has actually landed — check its `memory.md`, not just its tracker cell — before starting Phase 0 here — confirmed via Module 1's `memory.md`: Phases A/B/C landed, 50 tests, committed.
- [x] Spot-check 2–3 files against this doc's claims before writing code — read Thosmamis's actual payment path in full (`CashRequestPaymentView`, `CashRequest.process_payment`, `apps/accounts/mixins.py`'s `create_branch_transaction`/`_create_payment_transaction`). Found this doc's own claim about `select_for_update` in Thosmamis's payment path was wrong — see `memory.md` and the correction now in `architecture.md`.
- [x] Logged in `memory.md`

## Phase 0 — Branch-backed fund validation (P0, do before everything else in this module)
**Status:** complete (2026-08-09)
**Depends on:** Module 1 Phase B (Branch model) and Phase C (BranchTransaction ledger) — hard blocker, do not start until both have cleared their exit criteria

- [x] Add `branch` FK to `CashRequest` (which branch this expense is paid from) — set explicitly by `process_payment()`, not auto-picked the way Thosmamis does (see `design.md` §3).
- [x] Add `vehicle` FK, and `is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request` classification flags
- [x] Rework `record_payment` (or introduce a dedicated `process_payment` matching Thosmamis's naming) to: re-validate the paying branch's balance immediately before debiting (inside the lock, not from a stale read), compute the debit as amount + transaction charges, reject with a structured insufficient-funds response (`error_code`/`available_amount`/`max_payable_amount`), and debit the branch through Module 1's `BranchTransaction` ledger on success — `CashRequest.process_payment()`, replacing the old `record_payment()` entirely (deleted, not deprecated — it never checked anything and keeping it around would just be a second, still-broken way to mark a request paid). Genuinely locked this time (`select_for_update` via `Branch.update_balance()`), unlike Thosmamis's own unlocked version — see `memory.md`.
- [x] Port the role-based payment-method rule (MD can only pay bank-preferred requests) using Module 1 Phase A's role layer — confirm this rule with the business first, see `design.md` §3 — confirmed with the business: yes, port it, mapped to Freightbase's `owner` role. `apps/cash/permissions.py::can_process_payment`.
- [x] Tests: payment rejected when branch balance is insufficient (including the concurrency case — two concurrent payment attempts against the same branch shouldn't both succeed past the balance), branch balance correctly debited on success, transaction charges included in the debit, cross-tenant isolation for branch balances specifically — `apps/cash/tests/test_payment.py`, 13 tests including a real multi-threaded concurrency test.

## Phase A — Multi-level approval (P0)
**Status:** complete (2026-08-09)
**Depends on:** Module 1 Phase A (role layer) for approver-role checks; can proceed in parallel with Phase 0 since it doesn't touch balances directly, but payment (Phase 0) must not be reachable until a request has cleared this phase's approval chain

- [x] `CashSystemConfiguration` model (tenant-scoped singleton): approval_levels, approver roles/max-amounts per level, payment_processor_role, default_currency — **no `payment_processor_role`**: dropped, see `memory.md`'s 2026-08-09 finding (Thosmamis's own field is vestigial, and Phase 0 already fixed payment eligibility as a business rule, not a config value). Per-level approver role is genuinely enforced here, unlike Thosmamis's equivalent.
- [x] Seed a default config row on tenant provisioning (extend `provision_tenant`/`seed_demo`) — added to `provision_tenant.py`; also lazily guaranteed via `CashSystemConfiguration.get_or_create_default()` so a config row always exists regardless of provisioning path.
- [x] `RequestApproval` model: per-level approval record (level, approver, status, notes, timestamp) — created at decision time (not a pre-existing Pending placeholder later mutated, unlike Thosmamis — see `memory.md`).
- [x] Rework `CashRequestViewSet.approve` from a single flat check into a level-aware action reading from `CashSystemConfiguration` — this **replaces** the current `_is_admin(request)` gate, not just adds to it — done; `reject` reworked identically.
- [x] `by-approver` list view (an approver's pending queue) — `GET /cash-requests/by-approver/`.
- [x] Snapshot the required level count on the request at creation time (see `design.md` §5 edge case — reconfiguration mid-flight shouldn't retroactively change in-flight requests) — `CashRequest.required_approval_levels`, set in `save()` on creation from the amount + config at that moment.
- [x] Tests: multi-level approval respecting configured thresholds and roles; single-level tenants still work unchanged (don't regress the simple case); reconfiguration mid-flight doesn't affect in-flight requests — `apps/cash/tests/test_approval.py`, 11 tests, including the reconfiguration-snapshot test and a payment-gated-on-full-approval test.

## Phase B — Payments & bulk operations
**Status:** complete (2026-08-09)
**Depends on:** Phase 0 (branch debit must exist before bulk payment can use it) and Phase A (requests must be approved before payment)

- [x] Pre-payment validation view/check wired into the payment path — `GET /cash-requests/<id>/validate-payment/`, advisory only (real enforcement stays inside `process_payment()`'s lock).
- [x] Bulk payment endpoint + cancellation — atomic across the whole batch (see `design.md` §5 edge case) — `BulkPaymentBatch.pay()`/`.cancel()`, built on the already-correct `process_payment()`/`cancel_payment()` rather than duplicating debit logic. **Genuinely debits each request's principal**, unlike Thosmamis's own bulk-pay (see `memory.md`'s 2026-08-09 finding — a real bug in the source system, not ported).
- [x] Aggregate stats endpoint (by status/type/user) — `GET /cash-requests/stats/`, adapted to Freightbase's four classification flags in place of Thosmamis's single `request_type` field.
- [x] Tests: bulk payment totals correctness, validation rejects invalid payment attempts, bulk batch is all-or-nothing under a mid-batch failure — `apps/cash/tests/test_bulk_payment.py`, 15 tests, including the regression proof that each request's principal is actually debited and a mid-batch-failure test proving nothing is partially applied.
- Also built beyond the literal checklist, needed to make cancellation real rather than decorative (see `memory.md`): `CashRequest.cancel_payment()` (single-request payment reversal) and the `POST /cash-requests/<id>/cancel/` endpoint — corrected to match Thosmamis's actual working semantics (reverses a payment) rather than this doc's stale description ("cancel a request not yet paid").

## Phase C — Deposit depth
**Status:** complete (2026-08-09)
**Depends on:** nothing above — can be picked up independently/in parallel by a second developer

- [x] `ContainerDepositStatusHistory` for audit trail — genuinely trustworthy, not decorative: `deposit_status` was writable directly via `PATCH /container-deposits/<id>/` before this phase, which would have let a status change bypass history logging entirely. Made it read-only on the serializer; the only paths that can change it now (`set_status`/`mark_refunded`/`roll_over`) all log a history row. See `memory.md`.
- [x] `DepositRollOver` model — `container_deposit` → `clearance_file`, matching Thosmamis's actual working model (this doc originally described it more loosely as "new deposit or period" — corrected, see `architecture.md`).
- [x] Tests: deposit status history correctness, rollover flow — `apps/cash/tests/test_deposit.py`, 7 tests, including one proving the direct-PATCH bypass is actually closed.

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

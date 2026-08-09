# Module 8: Cash Management — Phases

## Verification checklist (completed before Phase 0 — see RULES.md §1)

- [x] Deep audit pass 2026-08-09: models + views + the actual payment code path read directly in both repos
- [ ] Re-check `git log` for both repos before Phase 0 actually starts, if implementation begins more than ~2 weeks after 2026-08-09
- [ ] Confirm Module 1 Phase B/C (Branch model + ledger) has actually landed — check its `memory.md`, not just its tracker cell — before starting Phase 0 here
- [ ] Spot-check 2–3 files against this doc's claims before writing code
- [x] Logged in `memory.md`

## Phase 0 — Branch-backed fund validation (P0, do before everything else in this module)
**Status:** not started
**Depends on:** Module 1 Phase B (Branch model) and Phase C (BranchTransaction ledger) — hard blocker, do not start until both have cleared their exit criteria

- [ ] Add `branch` FK to `CashRequest` (which branch this expense is paid from)
- [ ] Add `vehicle` FK, and `is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request` classification flags
- [ ] Rework `record_payment` (or introduce a dedicated `process_payment` matching Thosmamis's naming) to: re-validate the paying branch's balance immediately before debiting (inside the lock, not from a stale read), compute the debit as amount + transaction charges, reject with a structured insufficient-funds response (`error_code`/`available_amount`/`max_payable_amount`), and debit the branch through Module 1's `BranchTransaction` ledger on success
- [ ] Port the role-based payment-method rule (MD can only pay bank-preferred requests) using Module 1 Phase A's role layer — confirm this rule with the business first, see `design.md` §3
- [ ] Tests: payment rejected when branch balance is insufficient (including the concurrency case — two concurrent payment attempts against the same branch shouldn't both succeed past the balance), branch balance correctly debited on success, transaction charges included in the debit, cross-tenant isolation for branch balances specifically

## Phase A — Multi-level approval (P0)
**Status:** not started
**Depends on:** Module 1 Phase A (role layer) for approver-role checks; can proceed in parallel with Phase 0 since it doesn't touch balances directly, but payment (Phase 0) must not be reachable until a request has cleared this phase's approval chain

- [ ] `CashSystemConfiguration` model (tenant-scoped singleton): approval_levels, approver roles/max-amounts per level, payment_processor_role, default_currency
- [ ] Seed a default config row on tenant provisioning (extend `provision_tenant`/`seed_demo`)
- [ ] `RequestApproval` model: per-level approval record (level, approver, status, notes, timestamp)
- [ ] Rework `CashRequestViewSet.approve` from a single flat check into a level-aware action reading from `CashSystemConfiguration` — this **replaces** the current `_is_admin(request)` gate, not just adds to it
- [ ] `by-approver` list view (an approver's pending queue)
- [ ] Snapshot the required level count on the request at creation time (see `design.md` §5 edge case — reconfiguration mid-flight shouldn't retroactively change in-flight requests)
- [ ] Tests: multi-level approval respecting configured thresholds and roles; single-level tenants still work unchanged (don't regress the simple case); reconfiguration mid-flight doesn't affect in-flight requests

## Phase B — Payments & bulk operations
**Status:** not started
**Depends on:** Phase 0 (branch debit must exist before bulk payment can use it) and Phase A (requests must be approved before payment)

- [ ] Pre-payment validation view/check wired into the payment path
- [ ] Bulk payment endpoint + cancellation — atomic across the whole batch (see `design.md` §5 edge case)
- [ ] Aggregate stats endpoint (by status/type/user)
- [ ] Tests: bulk payment totals correctness, validation rejects invalid payment attempts, bulk batch is all-or-nothing under a mid-batch failure

## Phase C — Deposit depth
**Status:** not started
**Depends on:** nothing above — can be picked up independently/in parallel by a second developer

- [ ] `ContainerDepositStatusHistory` for audit trail
- [ ] `DepositRollOver` model
- [ ] Tests: deposit status history correctness, rollover flow

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

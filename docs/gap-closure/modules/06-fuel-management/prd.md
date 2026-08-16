# Module 6: Fuel Management — PRD

**Status:** 🟢 Feature-complete for documented scope — Phases A (order lifecycle), B (provider financial accounts, cash + credit only), C (truck fuel ledger), and D (price snapshots, office assets, structured checkpoints, trip-lifecycle fuel hooks) all done. Settlement ledger tire-medium half remains correctly blocked on Module 13, not a gap.
**Last verified against live code:** 2026-08-11, re-verification pass against `thosmamis_backend` (the correct reference repo). `apps/fuel_management/models/{fuel_order,fuel_order_approval}.py`, `services/fuel_order_service.py`, `views/fuel_order_views.py`, `services/ledger.py`, `models/provider.py` read in full. Freightbase's existing `apps/fuel` state confirmed directly at each phase, matching the flat file's own characterization exactly — no drift.

## 1. Why this module matters

Fuel is trip-critical operating cash the business spends constantly, and Thosmamis controls it with the same rigor as a cash request: multi-level approval, a real state machine (pending → approved → issued, with cancel available at either of the first two states), and full audit trail (who requested, who approved, who issued, when). Freightbase's current `FuelOrder` is a bare CRUD record — `order_status` is freely `PATCH`-able with no transition validation, exactly the same shape of gap Module 4 Phase A found and closed for `Trip`.

This module is genuinely larger than "add the fuel order state machine," though — the flat file's own audit found four coupled subsystems in Thosmamis: order lifecycle, provider financial accounts (credit/inventory-backed balances), a settlement ledger, and structured consumption checkpoints (shared with Module 4). This PRD scopes **Phase A only** (order lifecycle) — the other three are real, larger pieces of work, at least one of which (provider financial accounts) explicitly needs a business decision before it can be built responsibly (see `phases.md`).

## 2. Scope

**Phase A (this pass) — Fuel order lifecycle:**
- `FuelOrder` extended to a real state machine: pending → approved → issued, cancel available from pending/approved, reject available from pending
- `FuelOrderApproval` — multi-level approval, **reusing `apps.cash.CashSystemConfiguration` and `apps.cash.permissions.can_approve_at_level`/`is_eligible_approver` directly** rather than building a parallel fuel-specific config — Thosmamis itself reuses one shared `SystemConfiguration` for both cash and fuel approval (confirmed by reading `FuelOrder.can_be_approved_by()`, which imports `apps.cash_management.models.system_config.SystemConfiguration` directly)
- Lookup-by-trip / lookup-by-truck-assignment / stats-by-provider endpoints

**Phase B (next pass) — Provider financial accounts, cash + credit only:**
- `deposit-cash`/`repay-credit` actions and `payment_type='credit'` order-issuance accrual, reusing Module 8's branch-debit pattern directly. See `rules.md`'s 2026-08-11 decision entry — the four provider actions turned out to be fully specified in Thosmamis's code, not actually ambiguous; the real decision was scope (cash/credit now, tire-barter deferred), not semantics.
- **Tire-barter (`allocate-from-inventory`, `consume`, `settlement_medium`, `cached_tire_*`) deliberately deferred**, not forgotten — genuinely coupled to Kezmak's own tire-for-fuel arrangement and to Module 13 (Inventory, not started). Revisit once Module 13 exists and it's confirmed whether tire-barter should be general/tenant-configurable or stays Kezmak-specific.

**Phase C (this pass) — Truck fuel ledger:**
- `TruckFuelBalance`/`TruckFuelTransaction`/`TruckFuelResetLog`, `TruckFuelService` (issuance/consumption/adjustment/reset/statistics/statement), `FuelOrder.issue()` wired to record issuance automatically. Checkpoint-driven consumption (`consumption_checkpoint`, `affects_balance`) deliberately not ported — see `rules.md`'s 2026-08-11 decision, waits on Phase D's structured checkpoints.

**Not yet scoped, deliberately deferred (see `rules.md`):**
- **Settlement ledger tire-medium half** — the cash/credit half already shipped in Phase B (`SettlementLedgerEntry`'s `medium` field already reserves a `tire` choice); waits on Module 13 same as tire-barter above.
- **Structured consumption checkpoints** — a shared feature with Module 4's trip-checkpoint planning (already documented as a coupling point in Module 4's `architecture.md` §4); building it inside this module alone without Module 4's insertion points re-confirmed would risk the same kind of drift Module 4's own docs already warn against.
- **Fuel price snapshots, office assets** — smaller, explicitly lower-priority per the flat file's own phasing.

## 3. User stories

- As a driver/coordinator, I need to request fuel for a trip and have it go through the same approval chain as a cash request, so fuel spend is controlled the same way every other operating expense is.
- As an HOD/Finance approver, I need to approve or reject a fuel order at my level, with liters approved potentially differing from liters requested, so partial approvals are possible without a separate workflow.
- As a fuel station operator/dispatcher, I need to mark an approved order as issued (with actual liters dispensed, which may differ from approved), so the order's final state reflects what was actually given out.
- As an operations manager, I need to look up all fuel orders for a specific trip or truck assignment, and see stats broken down by provider, so I can reconcile fuel spend per trip/provider.

## 4. Acceptance criteria

- [x] A fuel order can move through pending → approved → issued with the same multi-level approval rules as `CashRequest`, reusing the same tenant configuration. (Phase A)
- [x] Rejection and cancellation are both real, tested transitions with correct guards (can't approve/reject a decided order, can't cancel an issued one). (Phase A)
- [x] Orders are queryable by trip and by truck assignment; a stats-by-provider report exists. (Phase A)
- [x] (Phase B, scoped to cash + credit only) Provider deposit-cash/repay-credit and credit-on-issue operations correctly reflect balance changes; tire-barter explicitly out of scope until Module 13 exists.
- [x] (Phase C) Every truck has a running fuel balance that updates correctly on each transaction.
- [x] (Phase D) Price snapshots and office assets exist.
- [x] (Phase D) Structured consumption checkpoints exist, with a working chaining/select_for_update-locked create path, and the trip-lifecycle carryover-attribution/completion-gate hooks are wired into `start_trip()`/`complete_trip()`.

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 8 (Cash Management) | Reuses `CashSystemConfiguration`/`can_approve_at_level`/`is_eligible_approver` directly | Met |
| Module 4 (Fleet/Transportation) | `FuelOrder.trip`/`truck_assignment` FKs | Met — 🟢 feature-complete |

| Blocks | Why |
|---|---|
| Module 13 (Inventory) | Provider financial accounts (Phase B) are the other half of the tire-for-fuel-value integration Module 13's own scoping needs to account for |

Module 4's fuel-checkpoint coupling point (`architecture.md` §4) is resolved as of Phase D (2026-08-12) — `start_trip()`/`complete_trip()` now carry the carryover-attribution/completion-gate hooks this module was blocking.

## 6. Success metrics

- Zero instances of a fuel order reaching an inconsistent state (e.g. `issued` with no `issued_by`/`issued_at`) — verified by the transition-guard test suite.
- Approval-level reuse from Module 8 introduces zero duplicated approval logic — confirmed by code review, not just a design intent.

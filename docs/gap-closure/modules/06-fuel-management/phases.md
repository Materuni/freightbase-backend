# Module 6: Fuel Management — Phases

> Authoritative implementation tracker. See `../../RULES.md` §3 for the phase-completion gate.

## Phase A — Fuel order lifecycle
**Status:** ✅ Done (2026-08-11)
**Depends on:** Module 8 (Cash Management, for `CashSystemConfiguration`/`can_approve_at_level`) — met; Module 4 (Fleet/Transportation, for `Trip`/`TruckAssignment`) — met

- [x] `FuelOrder` extended: concurrency-safe `order_number`, `order_source`, `truck_assignment`/`clearance_file` FKs, `currency`, `payment_type`, `requested_by`/`approved_by`/`approved_at`/`issued_by`/`issued_at`, `notes`/`reference_code`, `rejected` added as a real distinct `order_status`
- [x] `FuelOrderApproval` model, mirroring `apps.cash.RequestApproval` field-for-field
- [x] `next_required_level()`/`record_approval_decision()` ported onto `FuelOrder`, reusing `CashSystemConfiguration`/`can_approve_at_level`/`is_eligible_approver` directly
- [x] `FuelOrderViewSet`: approve/reject/issue/cancel/by-approver/stats actions, lookup-by-trip/truck_assignment via existing filter style
- [x] Tests: every invalid transition rejected, two-level approval chain, real-liters-approved-differs-from-requested case, cross-tenant isolation, concurrency test for order numbering
- [x] Docs: this kit's six files; `README.md` tracker row updated
- [x] Full suite passing; committed locally (no push)

## Phase B — Provider financial accounts: cash + credit only (unblocked 2026-08-11, tire-barter deferred)
**Status:** ✅ Done (2026-08-11)
**Depends on:** nothing new — Module 8's branch-debit pattern (`Branch.update_balance`/`has_sufficient_balance`, `BranchTransaction`) is already built and directly reusable.

**Scope decision (2026-08-11):** Re-read Thosmamis's actual `SettlementLedgerService`/`FuelOrderService.issue()` directly (`apps/fuel_management/services/ledger.py`, `fuel_order_service.py`) rather than treating this as unspecified — the four actions are fully defined there, not actually ambiguous at the mechanics level: `deposit-cash` credits a provider's cash balance (optionally debiting a branch); `repay-credit` reduces `cached_amount_owed` (optionally debiting a branch); `cached_amount_owed` is incremented automatically when a `FuelOrder` is issued with `payment_type='credit'`, checked against `credit_limit`. `allocate-from-inventory`/`consume` move tires between the warehouse and a provider's tire balance — this half is genuinely coupled to Kezmak's own tire-barter arrangement with fuel providers and to Module 13 (Inventory), which doesn't exist yet. Human decision: build cash + credit only in this phase, matching Module 8's proven branch-debit pattern; defer tire-barter until Module 13 exists and it's confirmed as something to expose generally, not just port for Kezmak. See `rules.md` for the full account.

- [x] `FuelProvider` extended: `cached_cash_balance`, `cached_amount_owed`, `credit_limit`, `allows_credit`, `default_currency` (tire fields — `cached_tire_quantity`/`liters`/`value`, `settlement_medium` — deliberately not added yet; see scope decision above)
- [x] `SettlementLedgerEntry` model, cash/credit-relevant fields only (no `tire_specification`/`tire_inventory_lot`/`quantity_tires` yet); `medium` field kept (cash/tire choices) so a future tire phase is purely additive; `fuel_order` is a real FK (not Thosmamis's JSON `metadata` blob) — a deliberate improvement, see `rules.md`
- [x] `deposit-cash` and `repay-credit` actions on `FuelProviderViewSet` (`FuelProvider.deposit_cash()`/`repay_credit()` model methods), each reusing `Branch.has_sufficient_balance`/`update_balance` + `BranchTransaction` exactly as Module 8/5's payment paths do, when a source branch is given
- [x] `FuelOrder.issue()` (Phase A) extended: `payment_type='credit'` increments `cached_amount_owed` (checked against `credit_limit` and `allows_credit`); `payment_type='deposit'`/cash draws down `cached_cash_balance`, raising if insufficient (no branch auto-fund fallback — Thosmamis's `_check_can_fund_from_branch` bridge is part of the deferred hybrid/tire logic, not ported this phase). Wrapped in the same transaction as the order's own state change, so a rejected balance check leaves the order untouched (`order_status` stays `approved`)
- [x] Provider balance report (`FuelProviderViewSet.balances`, cash + credit columns only)
- [x] Tests: deposit/repay each with and without a source branch, credit-limit enforcement on order issuance, credit-disallowed rejection, insufficient-cash rejection leaving the order untouched, cross-tenant isolation — `apps/fuel/tests/test_provider_ledger.py`, 14 tests. Phase A's `issue()` tests updated to fund the provider first, since balance enforcement is now real (see `memory.md`).

## Phase C — Truck fuel ledger
**Status:** ✅ Done (2026-08-11)
**Depends on:** Phase A — met (an issued `FuelOrder` drives a truck fuel transaction, confirmed by reading `truck_fuel_service.py`/`fuel_order_service.py`'s `record_issuance()` call directly)

- [x] `TruckFuelBalance` (1:1 `fleet.Vehicle`), `TruckFuelTransaction`, `TruckFuelResetLog` — mirrors Thosmamis's models field-for-field, minus `consumption_checkpoint`/`affects_balance` (deliberately deferred to Phase D alongside structured checkpoints — see rules.md)
- [x] `TruckFuelService` (`apps/fuel/services/truck_fuel_service.py`): `record_issuance`/`record_consumption`/`record_adjustment`/`reset_fuel_counter`/`get_truck_balance`/`get_truck_statistics`/`get_truck_statement`
- [x] `FuelOrder.issue()` extended to call `TruckFuelService.record_issuance()` when the order resolves to a vehicle (`order.vehicle` or `order.truck_assignment.vehicle`) — matches Thosmamis's `issue_fuel()` wiring
- [x] `TruckFuelBalanceViewSet`/`TruckFuelTransactionViewSet`: recalculate, record-consumption, adjust, reset, statistics, statement actions
- [x] Balance recalculation logic, statistics/statement views
- [x] Tests: issuance wiring (with/without a resolvable vehicle), consumption draw-down + insufficient-balance rejection, adjustment (positive/negative-result-rejected/role-gated), reset (baseline + audit log + role-gated), recalculate, statistics, statement running-balance, transaction list filter, cross-tenant isolation — `apps/fuel/tests/test_truck_fuel.py`, 14 tests

## Phase D — Checkpoints, settlement ledger, price snapshots, office assets
**Status:** ✅ Done (2026-08-12) — settlement ledger tire-medium half remains correctly blocked on Module 13 (see `rules.md`), not a gap in this phase
**Depends on:** Phase B (settlement ledger settles provider balances) — met; coordinate checkpoints with Module 4's already-documented coupling point (`04-fleet-transportation/architecture.md` §4) before building the deferred half

**Scope split (2026-08-12):** Re-read Thosmamis's checkpoint system in full (`models/fuel_checkpoint.py`, `TruckAssignment.compute_from_orders_liters()`/`compute_from_balance_liters()`/`attribute_balance_to_trip()`/`get_trip_fuel_liters_summary()` in `transportation/models/trip.py`, the fuel-completion gate in `transportation/views/trip_views.py`) — it's a genuinely large, separately-evolved feature (19 migrations in Thosmamis, including production backfill/bug-fix migrations), with its own `FuelOrderTruckAllocation` model not yet even scoped on the Freightbase side. Given a live time constraint this session, split Phase D: ship the small, self-contained pieces first (`FuelPriceSnapshot`, `OfficeAsset` + `FuelOrder.office_asset`), then work the deferred checkpoint half in its own dedicated, further-chunked pass (started 2026-08-12) rather than compress a business-critical trip-completion gate into one rushed implementation. Human-confirmed via AskUserQuestion, not assumed.

- [x] `FuelPriceSnapshot` — provider/station-scoped price-per-liter history, matches Thosmamis field-for-field. Not yet wired into `FuelOrder.save()` as an automatic price source (still manual `unit_price`, Phase A) — a later refinement
- [x] `OfficeAsset` (vehicle/generator) + `FuelOrder.office_asset` FK (single primary asset; Thosmamis's `office_assets` M2M for "additional assets on one order" not ported — no evidence it's needed yet)

**Checkpoint half, chunk 1 of 3 (2026-08-12) — models + ledger sync, done:**
- [x] `FuelCheckpointCity`/`FuelCheckpoint`/`TripFuelCheckpoint`/`FuelConsumptionCheckpoint` — matches Thosmamis field-for-field. No `FuelOrderTruckAllocation`: every `FuelOrder.truck_assignment` is already a direct single FK here, matching Thosmamis's own single-truck fallback path exactly, so it isn't needed unless multi-truck-per-order splitting becomes a real requirement — see rules.md
- [x] `TruckFuelTransaction` extended with `consumption_checkpoint` (real FK, added now that the model exists) and `affects_balance` (lets a carry-over attribution row exist without moving the physical tank balance); `TruckFuelBalance.recalculate_balance()` updated to skip `affects_balance=False` rows
- [x] `TruckFuelService.sync_consumption_checkpoint()`/`record_trip_balance_attribution()` — the former called directly from `FuelConsumptionCheckpoint.save()` rather than via a Django signal (Thosmamis wires it through `post_save`); same effect, one fewer moving part
- [x] `TruckAssignment.compute_from_orders_liters()`/`compute_from_balance_liters()`/`compute_carryover_liters_to_attribute()`/`attribute_balance_to_trip()`/`get_trip_fuel_liters_summary()` — the last trimmed vs Thosmamis (core reconciliation-gap number ported; the 5-cause diagnostic breakdown deliberately not, see rules.md)
- [x] Tests: `apps/fuel/tests/test_fuel_checkpoints_core.py`, 14 tests (ratio computation, ratio override, snapshot-freeze-not-recomputed, checkpoint↔ledger sync on create and on odometer update, attribution not touching physical balance, mismatched-vehicle rejection, orders-liters aggregation, carryover + idempotent attribution, trip fuel summary with and without a reconciliation gap, plan ordering, cross-tenant isolation). Also found and documented a real invariant in `recalculate_balance()` — see rules.md.

**Checkpoint half, chunk 2 of 3 (2026-08-12) — trip-lifecycle hooks, done:**
- [x] `start_trip()`: attributes each assignment's carried-over truck balance to the trip (ledger-only, ignores if no `user` passed for backward compatibility with existing callers)
- [x] `complete_trip()`: fuel-completion gate — blocks on open checkpoints (`to_odometer_reading` unset) or fuel-attributed-with-zero-consumption, unless `force_complete=True` with a required `override_reason` (appended to the new `Trip.special_instructions` field)
- [x] `TripViewSet.complete` action passes `force_complete`/`override_reason`/`user` through; `TripSerializer` exposes `special_instructions` (read-only)
- [x] Tests: `apps/transportation/tests/test_trip_fuel_hooks.py`, 11 tests (carryover attribution with/without a user, zero-balance no-op, open-checkpoint block, fuel-without-consumption block, clean completion with no fuel activity, clean completion when consumption matches, force_complete without/with reason, wrong-status guard still enforced, cross-tenant isolation)

**Checkpoint half, chunk 3 of 3 (2026-08-12) — views/serializers/endpoints, done:**
- [x] `FuelCheckpointCityViewSet`/`FuelCheckpointViewSet`/`TripFuelCheckpointViewSet` — plain CRUD
- [x] `FuelConsumptionCheckpointViewSet` — `create()` auto-derives `from_odometer_reading` from the assignment's previous checkpoint (chaining) under a `select_for_update` lock; `update`/`partial_update` odometer-only
- [x] `bulk_create_for_trip` action — one checkpoint per active assignment on a trip for a given segment, `skip_existing_open` default True
- [x] `TripViewSet.fuel_summary` (per-assignment + rolled-up trip totals) and `TripViewSet.attribute_fuel_balance` (manual/late carry-over attribution) actions
- [x] Tests: `apps/fuel/tests/test_fuel_checkpoint_views.py`, 10 tests (city/segment CRUD, first-checkpoint-requires-from-odometer, chaining via a real request, odometer update, bulk-create covering all assignments, bulk-create skipping an open row, trip fuel-summary aggregation, attribute-balance with and without something to attribute, cross-tenant isolation). Found and fixed a real bug: JSON request values reaching `FuelConsumptionCheckpoint.save()`'s raw Decimal arithmetic as strings, not yet coerced — Django doesn't coerce field values on plain attribute assignment the way serializer validation does.

Module 6 Phase D's structured-checkpoint half is now feature-complete (all 3 chunks done). Settlement ledger tire-medium half remains correctly blocked on Module 13 (unchanged from Phase B's decision, see `rules.md`).
- [x] Tests: `apps/fuel/tests/test_price_snapshot_office_asset.py`, 5 tests (create, FuelOrder linkage, filter-by-provider, non-positive-price rejection, cross-tenant isolation)

---

## Verification checklist (this pass, 2026-08-11)

- [x] Re-checked `git log`/live code for `apps/fuel` (Freightbase) and `apps/fuel_management` (Thosmamis) — flat file's characterization confirmed accurate, no drift
- [x] Read `fuel_order.py` (551 lines) and `fuel_order_approval.py` (148 lines) in full, not skimmed
- [x] Spot-checked Freightbase's existing `apps/fuel` state directly before writing any "current state" claim
- [x] Checked upstream dependency (Module 8: `CashSystemConfiguration`, `can_approve_at_level`, `is_eligible_approver`) by reading `apps/cash/models/system_config.py`/`request_approval.py`/`permissions.py` directly
- [x] Found and documented a real gap in Thosmamis's own code (rejected orders never get a distinct `order_status`) rather than porting it silently
- [x] Logged this verification pass in `memory.md`

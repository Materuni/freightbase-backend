# Module 6: Fuel Management — Module-Specific Rules

## Sequencing rules specific to this module

Phase C and D can, in principle, proceed independently of Phase B if picked up out of order, but re-verify their own dependencies fresh at that point rather than assuming this doc's snapshot is still current.

## Decision (2026-08-11): Phase B ships cash + credit only; tire-barter deferred, not guessed at

Phase B was originally logged as a genuine blocker on the theory that `allocate-from-inventory`/`consume`/`deposit-cash`/`repay-credit` had unconfirmed real-money/inventory semantics. That was wrong at the mechanics level — a direct read of Thosmamis's `apps/fuel_management/services/ledger.py` (`SettlementLedgerService`) and `fuel_order_service.py` (`FuelOrderService.issue()`) shows all four actions fully and precisely specified:

- `deposit-cash` credits `FuelProvider.cached_cash_balance`; optionally debits a `source_branch` via `Branch.update_balance`/`has_sufficient_balance` and logs a `BranchTransaction` — the exact same pattern Module 8 (Cash) and Module 5 (Finance) already use for real money movement.
- `repay-credit` reduces `cached_amount_owed`, same optional branch-debit shape.
- `cached_amount_owed` (credit extended by a provider) is incremented automatically inside `FuelOrderService.issue()` when a fuel order is issued with `payment_type='credit'`, checked against `FuelProvider.credit_limit` before allowing it.
- `allocate-from-inventory`/`consume` move tires between the warehouse (`TireInventoryLot`) and a provider's tire balance (`cached_tire_quantity`/`liters`/`value`) — this is a real, live barter arrangement in Thosmamis (fuel providers accept tires as a settlement medium alongside or instead of cash), and it's the mechanism side of the tire-inventory-for-fuel-value integration Module 13 also touches.

The remaining real, human decision was scope, not semantics: whether Freightbase — a multi-tenant SaaS product, not Kezmak's own single-tenant system — should port Kezmak's specific tire-barter arrangement now, or ship the generally-applicable cash/credit half first. **Decided: cash + credit only for this phase.** Tire-barter (`allocate-from-inventory`/`consume`, `cached_tire_*` fields, `settlement_medium`) is deferred until Module 13 (Inventory) exists and it's confirmed whether tire-barter should be a general tenant-configurable feature or stays Kezmak-specific. `FuelOrder.issue()`'s hybrid/tire-fallback logic and its branch-auto-fund bridge for cash shortfalls are deferred alongside it, for the same reason — see `phases.md` Phase B for the resulting build list.

Whoever picks up Module 13 should read this entry before scoping the tire-exchange question — the fuel-provider half of that integration is now explicitly cash/credit-only until Module 13 exists, not silently incomplete.

**Implemented as documented above (2026-08-11).** `FuelProvider.deposit_cash()`/`repay_credit()` and `FuelOrder.issue()`'s credit/cash accrual match this decision exactly — see `phases.md` Phase B for the checked-off build list and `memory.md` for the implementation pass notes. One deliberate improvement over Thosmamis: `SettlementLedgerEntry.fuel_order` is a real FK, not the JSON `metadata` blob Thosmamis's `SettlementLedgerEntry` uses to link back to an order — a proper FK lets reports/joins query it directly, and the `medium` field (cash/tire choices) is kept from the start so a future tire phase is additive rather than a migration that reshapes the table.

## Decision: reused `apps.cash.CashSystemConfiguration` directly, no `FuelSystemConfiguration`

Thosmamis's own `FuelOrder`/`FuelOrderApproval` import `apps.cash_management.models.system_config.SystemConfiguration` directly — confirmed by reading `can_be_approved_by()`/`approve()`/`FuelOrderApproval.approve()`, all of which reference the same shared config Thosmamis's cash-request module uses. Freightbase's Module 8 already built this exact mechanism (`CashSystemConfiguration`, `can_approve_at_level`, `is_eligible_approver`) — reused directly via cross-app import rather than duplicated. One tenant-wide approval policy for both cash and fuel, matching Thosmamis's own real design, not a Freightbase invention.

## Decision: `order_status='rejected'` is a real, distinct status — fixing a gap in Thosmamis's own code

Thosmamis's `FuelOrderApproval._update_main_fuel_order()` only handles `APPROVED`/`PARTIALLY_APPROVED`/`REJECTED` approval-status branches, but the `REJECTED` branch only zeroes `fo.liters_approved` — it never sets `fo.order_status`. A rejected fuel order's `order_status` stays `PENDING` forever in Thosmamis; the only observable trace of rejection is a `FuelOrderApproval` row with `approval_status='REJECTED'`, which `can_be_approved()`/`can_be_rejected()` check via `has_rejected_fuel_approval()` rather than via `order_status` itself. Confirmed by reading `_update_main_fuel_order()` directly, not assumed. Freightbase adds `rejected` to `FuelOrder.ORDER_STATUS` and sets it explicitly on rejection — a real, filterable status a UI/report can use directly, fixing the gap rather than porting it.

## Decision: concurrency-safe `order_number`, unlike Thosmamis's own `generate_order_number()`

Same class of bug already found and fixed for `Invoice.generate_invoice_number()` (Module 5) and originally avoided from the start for `ClearanceFile`/`CashRequest`: Thosmamis's `FuelOrder.generate_order_number()` has no locking at all. Built with the established `select_for_update`-then-allocate pattern from the start here, not retrofitted after a bug report.

## Decision (2026-08-11): Phase C ports Thosmamis's truck fuel ledger minus checkpoint sync

Read `apps/fuel_management/services/truck_fuel_service.py`, `models/truck_fuel_{balance,transaction,reset_log}.py`, `views/truck_fuel_views.py`, and `TRUCK_FUEL_TRACKING_PROPOSAL.md` in full. Thosmamis's `TruckFuelTransaction` has two fields not ported this phase: `consumption_checkpoint` (a FK to `FuelConsumptionCheckpoint`, which doesn't exist in Freightbase yet — that's Phase D's structured-checkpoint work) and `affects_balance` (a boolean that lets a checkpoint-driven "trip attribution" row skip changing the physical balance — meaningless without checkpoints to produce such rows). Adding either field now would be complexity with nothing using it. When Phase D builds `FuelConsumptionCheckpoint`, add both fields via a normal migration and port `TruckFuelService.sync_consumption_checkpoint()`/`record_trip_balance_attribution()` at that point — not before.

One related policy carried over deliberately: `TruckFuelBalance.current_liters` has no `MinValueValidator`, matching Thosmamis exactly. Manual consumption/adjustment are rejected by `TruckFuelService` before they'd go negative (ported from Thosmamis's own checks), but the field itself stays open so Phase D's checkpoint-driven consumption — which can exceed recorded issuances (fuel bought outside the system) — can be reconciled instead of silently clamped.

## Decision (2026-08-12): Phase D split — small pieces shipped, structured checkpoints deferred to a dedicated pass

Read Thosmamis's checkpoint system in full before deciding: `models/fuel_checkpoint.py` (`FuelCheckpointCity`/`FuelCheckpoint`/`TripFuelCheckpoint`/`FuelConsumptionCheckpoint` — the last with computed distance/consumption and a frozen before/after snapshot that must NOT be recomputed on edit, a real bug Thosmamis itself fixed), `TruckAssignment.compute_from_orders_liters()`/`compute_from_balance_liters()`/`compute_carryover_liters_to_attribute()`/`attribute_balance_to_trip()`/`recalculate_balance_attribution()` in `apps/transportation/models/trip.py`, and the fuel-completion gate inside `TripCompleteView` (blocks trip completion on open checkpoints or fuel-without-consumption, with a `force_complete`+`override_reason` escape hatch). There's also a `FuelOrderTruckAllocation` model referenced by `compute_from_orders_liters()` that hasn't been scoped on the Freightbase side at all — multi-truck allocation of one fuel order across several assignments.

This is a real, separately-evolved subsystem: Thosmamis has ~19 migrations against it, including named bug-fix/backfill migrations (`0026_fix_truck_balance_after_checkpoint_backfill`, `0015_backfill_truck_fuel_transactions_from_checkpoints`) — evidence it wasn't simple to get right the first time there either, and it gates a business-critical action (trip completion). Given a live time constraint this session, the human decision (via `AskUserQuestion`, not assumed) was to split Phase D rather than compress this into a single rushed pass: ship `FuelPriceSnapshot`/`OfficeAsset` (small, self-contained, no tricky logic) now, and treat structured checkpoints + the `trip_lifecycle.py` hooks as their own dedicated follow-up session.

**Whoever picks up the checkpoint half:** re-read this section's source files fresh (don't trust this summary alone), re-confirm `apps/transportation/services/trip_lifecycle.py`'s marked insertion points are still accurate (Module 4's own `architecture.md` §4 already warns not to skip this), and scope `FuelOrderTruckAllocation` before assuming `compute_from_orders_liters()` can port directly — it depends on a model that doesn't exist in Freightbase yet.

## Invariant: `TruckFuelBalance.recalculate_balance()` only knows `reset_opening_liters` + the ledger, never an out-of-band `current_liters`

Found while writing checkpoint tests (2026-08-12): `recalculate_balance()` (called by `TruckFuelService.sync_consumption_checkpoint()`'s update path, and directly via the `recalculate` action) always rebuilds `current_liters` from `reset_opening_liters` (default 0) plus every affects_balance-True transaction since `reset_at`. If a test (or any code) sets `TruckFuelBalance.current_liters` directly without going through `TruckFuelService.reset_fuel_counter()`, that value is invisible to any future recalculation and gets silently discarded the next time one runs. This matches Thosmamis's own `TruckFuelBalance.recalculate_balance()` exactly — not a Freightbase-introduced gap — but it's a real invariant, not obvious from the model alone: **a starting balance only "counts" for recalculation if it was set via `reset_fuel_counter()`.** Tests seeding a non-zero starting balance that will later go through any recalculation path (an updated/re-synced checkpoint, an explicit `recalculate` call) must seed it that way, not via a direct `TruckFuelBalance.objects.create(current_liters=...)`.

## Tenant-configuration decisions already made for this module

- Currency set is TZS/USD/ZMW, the same fixed set used everywhere else in this program.
- Approval policy is the same tenant-wide `CashSystemConfiguration` used by Module 8 — not a separate, independently-configurable fuel approval policy.

## Exceptions to the default testing/verification rules

None. `FuelOrder._next_order_number()` gets the same concurrency test every other sequential-numbering allocator in this program has.

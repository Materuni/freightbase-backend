# Module 6: Fuel Management

**Status:** 🟡 Partial — deeper gap than models alone showed: order lifecycle, provider accounts, and settlement ledger are all missing, not just the truck fuel balance
**Owner:** _unassigned_
**Thosmamis reference:** `apps/fuel_management/{models/{fuel_order.py, provider.py, station.py, fuel_order_approval.py, truck_fuel_balance.py, truck_fuel_transaction.py, truck_fuel_reset_log.py, price_snapshot.py, office_asset.py}, views/{fuel_order_views.py, provider_views.py, truck_fuel_views.py, ledger_views.py, fuel_checkpoint_views.py, report_views.py}, services/{fuel_order_service.py, ledger.py, truck_fuel_service.py}}`
**Freightbase location:** `apps/fuel/{models/{fuel_order.py, provider.py, station.py}, views/{fuel_orders.py, providers.py, stations.py}}`
**Verification:** models + views + services read directly in both repos

## Current state in Freightbase

Fuel orders, providers, and stations exist, but only as plain `ModelViewSet`s with no custom actions at all. Reading the Thosmamis view/service layer shows this module is considerably deeper than "add a truck fuel ledger":

- **Fuel orders are a full state machine**, not a request record: `approve`/`reject`/`issue-readiness`/`issue`/`cancel`/`revert-to-approved`/`cancel-issued-completely`, plus lookup-by-trip and lookup-by-assignment actions and a stats-by-provider report. Freightbase's `FuelOrderViewSet` has none of these transitions.
- **Fuel providers carry their own financial account**, not just a name/contact catalog entry: `allocate-from-inventory`, `consume`, `deposit-cash`, `repay-credit` actions on `FuelProviderViewSet` imply each provider has a credit/inventory-backed balance. `allocate-from-inventory`/`consume` call `SettlementLedgerService` directly and carry no deprecation notice — this is the still-active half of the tire-inventory-for-fuel-value linkage. (Module 13's audit found the *other* half, `TireExchange`, is explicitly deprecated in favor of this provider-side path and `TireSale.deposit_to_provider` — read Module 13's note before assuming which mechanism is primary.)
- **A separate settlement ledger exists** (`SettlementLedgerEntryViewSet`, with `stats` and `reverse` actions) — distinct from the truck-level fuel ledger, this appears to settle balances between the office/tenant and fuel providers.
- **Consumption checkpoints are structured, not free text**: `FuelCheckpointCityViewSet`, `FuelCheckpointViewSet`, `FuelConsumptionCheckpointViewSet` — a catalog of cities/checkpoints trucks are expected to log fuel consumption at, tying into Module 4's trip-checkpoint-planning views.
- Truck fuel views go beyond the ledger models already known: `TruckFuelStatisticsView`, `TruckFuelStatementView` (a formatted statement, likely for reconciliation/audit), and a `recalculate` action on balances.

What's missing is not just the truck-level fuel ledger — it's four coupled subsystems: order lifecycle, provider financial accounts, settlement ledger, and structured checkpoints, several of which also integrate directly with Module 4 (Fleet/Trips) and Module 13 (Inventory).

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| **Fuel order lifecycle** | approve/reject/issue-readiness/issue/cancel/revert-to-approved/cancel-issued-completely actions, `FuelOrderApproval` (multi-level, approved amount can differ from requested) | **None** — plain CRUD only, `fuel_order.py` model exists but no state transitions | **P0** |
| **Provider financial account** | `allocate-from-inventory`, `consume`, `deposit-cash`, `repay-credit` actions — provider carries a credit/inventory-backed balance | **None** — `FuelProviderViewSet` is plain CRUD | **P0** — confirmed integration point with Module 13 (Inventory) |
| **Settlement ledger** | `SettlementLedgerEntryViewSet` with `stats` and `reverse` actions | None | P1 |
| **Structured consumption checkpoints** | `FuelCheckpointCityViewSet`, `FuelCheckpointViewSet`, `FuelConsumptionCheckpointViewSet` — catalog-backed, ties into Module 4's trip checkpoint planning | None (Module 4's checkpoint gap and this are the same missing feature, coordinate the two docs) | P0 — shared blocker with Module 4 |
| Truck fuel balance | `TruckFuelBalance`: current liters (1:1 per truck), reset baseline, last transaction date, plus `TruckFuelStatisticsView`/`TruckFuelStatementView`/`recalculate` action | None | P1 |
| Truck fuel transactions | `TruckFuelTransaction`: typed, linked to a consumption checkpoint, odometer reading, location, running balance before/after, `affects_balance` flag | None | P1 |
| Truck fuel reset log | `TruckFuelResetLog`: audit trail of balance resets | None | P1 |
| Fuel price snapshots | `FuelPriceSnapshot`: currency, price per liter, effective date range | None | P2 |
| Office assets (non-vehicle fuel consumers) | `OfficeAsset`: generators etc. | None | P2 |

## Tenant-configuration decisions

- [ ] None of this module requires tenant-configurable business rules — it's operational ledger logic, a straight port. The only real decision is data-model placement: does `TruckFuelBalance` FK to `fleet.Vehicle` (Freightbase's existing model) — yes, confirm and use that FK rather than inventing a parallel truck reference.
- [ ] **Coordinate the checkpoint model with Module 4** before either module builds it independently — this is one feature (trip fuel-checkpoint planning) that happens to have views split across two Thosmamis apps.
- [ ] **Coordinate the provider inventory-allocation action with Module 13** before Module 13 is scoped — if tire-for-fuel exchange is confirmed as a real, kept business rule (per Module 13's open question), this is the other half of that same integration.

## Implementation checklist

**Phase A — Fuel order lifecycle (core gap, do first)**
- [ ] `FuelOrderApproval` model — multi-level, approved-amount-can-differ-from-requested
- [ ] Order state-machine actions: approve/reject/issue-readiness/issue/cancel/revert-to-approved/cancel-issued-completely, with the same transition guards as Thosmamis
- [ ] Lookup-by-trip / lookup-by-assignment / stats-by-provider endpoints
- [ ] Tests: every invalid transition rejected, approval respects multi-level config

**Phase B — Provider financial account (coordinate with Module 13)**
- [ ] Provider balance/credit model
- [ ] `allocate-from-inventory`, `consume`, `deposit-cash`, `repay-credit` actions — confirm exact semantics with the business before building (this affects Module 13's scope decision too)
- [ ] `ProviderBalanceReportView`-equivalent
- [ ] Tests for each account operation

**Phase C — Truck fuel ledger**
- [ ] `TruckFuelBalance` model (1:1 with `fleet.Vehicle`), current_liters, reset fields
- [ ] `TruckFuelTransaction` model: type, liters, transaction_date, odometer_reading, consumption_location, balance_before/after, affects_balance, reference_code
- [ ] `TruckFuelResetLog` model, `recalculate` action
- [ ] `TruckFuelStatisticsView`/`TruckFuelStatementView`-equivalent
- [ ] Balance-update logic mirroring Thosmamis's transaction → balance recalculation
- [ ] Tests: balance correctly updates on transaction, reset baseline correctly zeroes/adjusts running balance, `affects_balance=False` transactions don't change the balance

**Phase D — Checkpoints, settlement ledger, price snapshots, office assets**
- [ ] Structured checkpoint models (coordinate with Module 4's trip-checkpoint views — build once, reference from both)
- [ ] `SettlementLedgerEntryViewSet`-equivalent with reverse action
- [ ] `FuelPriceSnapshot` model
- [ ] `OfficeAsset` model
- [ ] These last two can trail behind Phases A–C if time-constrained

## Acceptance criteria
- [ ] A fuel order can move through its full lifecycle with the same transition rules and multi-level approval as Thosmamis
- [ ] Every truck has a running fuel balance that updates correctly on each transaction and can be reset with a documented baseline
- [ ] Provider financial account operations (allocate/consume/deposit/repay) are correctly reflected in both the provider's balance and, where applicable, the settlement ledger
- [ ] Truck fuel data links correctly to `fleet.Vehicle` (no parallel/duplicate truck reference introduced)

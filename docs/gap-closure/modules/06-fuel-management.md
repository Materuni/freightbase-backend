# Module 6: Fuel Management

**Status:** 🟡 Partial
**Owner:** _unassigned_
**Thosmamis reference:** `apps/fuel_management/models/{fuel_order.py, provider.py, station.py, fuel_order_approval.py, truck_fuel_balance.py, truck_fuel_transaction.py, truck_fuel_reset_log.py, price_snapshot.py, office_asset.py}`
**Freightbase location:** `apps/fuel/models/{fuel_order.py, provider.py, station.py}`

## Current state in Freightbase

Fuel orders, providers, and stations exist as the request/catalog layer. What's missing is the entire truck-level fuel ledger — the part that actually tracks how much fuel is in each truck over time and reconciles it.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Fuel order approval workflow | `FuelOrderApproval`: multi-level (`approval_level`, `approval_step`), approved_amount can differ from requested, status/notes/date | Not confirmed at this depth — verify | P1 |
| Truck fuel balance | `TruckFuelBalance`: current liters (1:1 per truck), reset baseline (opening liters, reset timestamp, reset notes), last transaction date | None | P1 |
| Truck fuel transactions | `TruckFuelTransaction`: typed transactions, liters, linked to a consumption checkpoint, odometer reading, location, running balance before/after, `affects_balance` flag, reference code | None | P1 |
| Truck fuel reset log | `TruckFuelResetLog`: audit trail of balance resets (opening liters, previous balance, timestamp) | None | P1 |
| Fuel price snapshots | `FuelPriceSnapshot`: currency, price per liter, effective date range, reference document | None | P2 |
| Office assets (non-vehicle fuel consumers) | `OfficeAsset`: generators etc. that also consume fuel, tracked alongside trucks | None | P2 |

## Tenant-configuration decisions

- [ ] None of this module requires tenant-configurable business rules — it's operational ledger logic, a straight port. The only real decision is data-model placement: does `TruckFuelBalance` FK to `fleet.Vehicle` (Freightbase's existing model) — yes, confirm and use that FK rather than inventing a parallel truck reference.

## Implementation checklist

**Phase A — Truck fuel ledger (core gap)**
- [ ] `TruckFuelBalance` model (1:1 with `fleet.Vehicle`), current_liters, reset fields
- [ ] `TruckFuelTransaction` model: type, liters, transaction_date, odometer_reading, consumption_location, balance_before/after, affects_balance, reference_code
- [ ] `TruckFuelResetLog` model
- [ ] Balance-update logic mirroring Thosmamis's transaction → balance recalculation (likely a signal or service function on transaction save — check Thosmamis `fuel_management/signals.py`-equivalent if present)
- [ ] Migration, serializers, views
- [ ] Tests: balance correctly updates on transaction, reset baseline correctly zeroes/adjusts running balance, `affects_balance=False` transactions don't change the balance

**Phase B — Approval workflow depth**
- [ ] `FuelOrderApproval` model if not already at Thosmamis's depth — multi-level approval with approved-amount-can-differ-from-requested logic
- [ ] Tests for approval chain

**Phase C — Price snapshots & office assets**
- [ ] `FuelPriceSnapshot` model
- [ ] `OfficeAsset` model
- [ ] These can be deferred behind Phase A/B if time-constrained — lower business criticality than the truck ledger

## Acceptance criteria
- [ ] Every truck has a running fuel balance that updates correctly on each transaction and can be reset with a documented baseline
- [ ] Fuel order approval enforces the same multi-level check as Thosmamis
- [ ] Truck fuel data links correctly to `fleet.Vehicle` (no parallel/duplicate truck reference introduced)

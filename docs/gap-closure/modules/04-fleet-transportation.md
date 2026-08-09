# Module 4: Fleet (Transportation)

**Status:** 🟡 Partial, thin
**Owner:** _unassigned_
**Thosmamis reference:** `apps/transportation/models/{vehicle.py, contract_terms.py, insurance.py, fine.py, note.py, charge.py, expense.py, destination.py, service.py, status.py, trip.py, payment.py}`
**Freightbase location:** `apps/fleet/models/{vehicle.py, driver.py}`, `apps/operations/models/trip.py`

## Current state in Freightbase

`Vehicle` (name, plate, type, manufacturer, model, year, capacity, operational_status), `Driver` (name, license number, phone), and `Trip` (reference, origin/destination, direction, dates, status, quotation, currency) exist — the bare skeleton of trip management. Thosmamis's transportation app has 9 model files covering everything around a vehicle and trip beyond the basic record.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Vehicle service payments | Tracked (per `test_vehicle_service_payment.py`) | None | P1 |
| Vehicle insurance | `VehicleInsurance`: provider, policy number, start/expiry dates, amount, payment tracking | None | P1 |
| Vehicle fines | `VehicleFine`: violation type/location, fine number, issuing authority, amount, currency, payment status, driver-at-time | None | P1 |
| Vehicle notes | `VehicleNote` + `VehicleNoteItem` (attachments) + `VehicleNoteAcknowledgment` — categorized (info/incident/etc.), priority, resolution tracking, staff acknowledgment trail | None | P2 |
| Contract terms | `ContractTermTemplate` (reusable per-tenant templates) + `TripContractTerm` (per-trip terms, can be custom or from template) | None | P1 |
| Trip additional charges | `TripAdditionalCharge` (typed, dated period, amount) + `TripAdditionalChargeVehicle` (per-vehicle split) — feeds into `finance.Invoice` line items | None | P1 (also blocks Finance module invoicing depth) |
| Transportation expense | `TransportationExpense`: linked 1:1 to a `cash_management.CashRequest`, category, requested vs. approved amount | None (blocked on Module 5/Cash depth) | P1 |
| Destination catalog | `destination.py` — reusable destination list | Trip stores origin/destination as free text | P2 |
| Fuel-consumption-per-trip | Tracked via `fuel_management` linkage | Not confirmed — verify against Module 6 | P1 |
| Driver depth | License issue/expiry dates, `driver_status` (AVAILABLE/ASSIGNED/ON_TRIP), `is_driver_license_valid()`, `days_until_license_expiry()`, `is_available_for_trip()` | Only name/license number/phone — no status, no expiry tracking | P1 |
| Vehicle-driver assignment history | `get_current_trip_assignment()` on user | Not confirmed — verify | P1 |

## Tenant-configuration decisions

- [ ] **Driver status field placement.** Thosmamis puts driver fields directly on `User`. Freightbase has a separate `fleet.Driver` model. This needs to be reconciled with Module 1's decision (see `01-accounts-branches.md` Phase C) — recommend keeping `fleet.Driver` separate (cleaner tenant-app boundary, since `accounts` is a shared-schema app and driver records are tenant-specific), and adding a FK from `Driver` to `User` when a driver also needs system login.
- [ ] **Contract term templates** are naturally tenant-configurable already (that's the point of `ContractTermTemplate`) — no decision needed, just port it.
- [ ] **Destination catalog vs. free text.** Decide if a structured destination list (as Thosmamis added) is worth it now or if free-text origin/destination is fine until multiple tenants show a pattern worth catalog-ing.

## Implementation checklist

**Phase A — Vehicle depth**
- [ ] `VehicleInsurance` model + endpoints
- [ ] `VehicleFine` model + endpoints
- [ ] Vehicle service payment tracking (model TBD — check if Thosmamis models this as a `TransportationExpense` category or a dedicated model before designing)
- [ ] Migration + tests

**Phase B — Driver depth**
- [ ] Extend `Driver`: license issue/expiry dates, `driver_status`, methods for license validity/expiry/availability (port logic from Thosmamis `User` methods)
- [ ] Driver-trip assignment history / current assignment lookup
- [ ] Tests: license expiry warnings, availability checks

**Phase C — Trip depth**
- [ ] `ContractTermTemplate` + `TripContractTerm` models
- [ ] `TripAdditionalCharge` + `TripAdditionalChargeVehicle` models (coordinate with Module 5 — these feed invoice line items)
- [ ] `TransportationExpense` model, FK'd to `cash.CashRequest` (coordinate with Module 8)
- [ ] Vehicle notes (`VehicleNote`, can defer attachments/acknowledgment to a later pass)
- [ ] Tests: additional-charge-to-invoice flow, expense-to-cash-request linkage

## Acceptance criteria
- [ ] A vehicle's full compliance picture (insurance, fines, service history) is visible from its record
- [ ] A driver's license validity and current assignment are queryable exactly as in Thosmamis
- [ ] A trip can carry contract terms and additional charges that flow into an invoice

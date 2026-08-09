# Module 4: Fleet (Transportation)

**Status:** 🟡 Partial, thin — trip lifecycle state machine is the main discovery, not just missing side-models
**Owner:** _unassigned_
**Thosmamis reference:** `apps/transportation/{models/{vehicle.py, contract_terms.py, insurance.py, fine.py, note.py, charge.py, expense.py, destination.py, service.py, status.py, trip.py, payment.py}, views/{trip_views.py, vehicle_views.py, status_views.py, insurance_views.py, fine_views.py, note_views.py, payment_views.py, charge_views.py, service_views.py, expense_views.py, destination_views.py}}`
**Freightbase location:** `apps/fleet/{models/{vehicle.py, driver.py}, views/{vehicles.py, drivers.py}}`, `apps/operations/{models/trip.py, views/trips.py}`
**Verification:** models + views read directly in both repos — this module's real gap is materially larger than the original models-only pass showed

## Current state in Freightbase

`Vehicle`, `Driver`, and `Trip` exist as bare `ModelViewSet`s (`VehicleViewSet`, `DriverViewSet`, `TripViewSet`) — standard list/create/retrieve/update/delete with filtering and search, no custom actions on any of them. That's the accurate starting point.

**The bigger discovery, from reading `trip_views.py` (1,270+ lines) rather than just `trip.py`'s fields:** Thosmamis's trip isn't a record with a status field — it's a real state machine with side effects. `TripStartView`, `TripDeliverView`, `TripReturnView`, `TripCompleteView`, `TripCancelView` each enforce valid state transitions (e.g. can't start an already-in-progress, cancelled, or completed trip; can't start a trip with zero truck assignments) and trigger real consequences: starting a trip attributes carried-over fuel balance to it (ledger-only) on every assigned truck, and a signal cascades truck/driver status changes (ASSIGNED → DEPARTED → ON_TRIP) automatically. There's also a **multi-truck trip model** (`TripWithTrucksCreateView`, `TruckAssignmentListView`/`CreateView`/`UpdateView`/`DeleteView`, `TruckAssignmentStatusHistoryView`) — a single trip can have multiple truck assignments, each individually tracked through its own status history — and **fuel checkpoint planning is embedded directly in the trip workflow** (`TripFuelSummaryView`, `TripFuelCheckpointPlanListCreateView`, `TripFuelCheckpointBulkCreateView`, `TripFuelRecalculateCarryoverView`, `TripFuelAttributeBalanceView`), tightly coupling this module to Module 6 (Fuel Management) in a way the models alone don't show.

Freightbase's `Trip` has none of this: no lifecycle actions, no multi-truck assignment, no fuel checkpoint integration, and `trip_status` is just a field anyone can PATCH via the standard `ModelViewSet` update with no transition validation at all. This is the single largest surface-area gap found in this audit pass so far — bigger than the missing side-models (insurance/fines/contracts) that the original models-only doc focused on.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| **Trip lifecycle state machine** | `TripStartView`/`TripDeliverView`/`TripReturnView`/`TripCompleteView`/`TripCancelView` — valid-transition enforcement, side effects (truck/driver status cascade via signal, fuel balance attribution on start) | **None** — `trip_status` is a freely-PATCHable field, no transition rules, no side effects | **P0** |
| **Multi-truck trip assignment** | `TripWithTrucksCreateView`, full `TruckAssignment` CRUD + status history per assignment | **None** — `Trip` has a single `vehicle` reference (verify), no per-assignment tracking | **P0** |
| **Trip↔fuel checkpoint integration** | Checkpoint planning, bulk creation, carryover recalculation, fuel summary — all embedded in the trip views | **None** | P0 — coordinate directly with Module 6, this is one integrated feature split across two module docs, not two separate features |
| Trip payments | `TripPaymentListView`/`CreateView`/`UpdateView`/`DeleteView` + `TripPaymentConfirmView`, gated `IsMDorHODorTransportationManager` | None found | P1 |
| Trip contract terms | `TripContractTermListCreateView`/`DetailView`, `ContractTermTemplate` (reusable) | None | P1 |
| Trip additional charges | `TripChargeListCreateView` + `TripChargeCancelView`, gated `CanManageTripCharges`, feeds `finance.Invoice` line items | None | P1 (also blocks Finance module invoicing depth) |
| Vehicle service workflow | `VehicleServiceCreateView`/`VerifyView`/`ApproveView`/`PaymentValidationView`/`PaymentView` — a full create→verify→approve→pay pipeline, not a single record | None | P1 |
| Vehicle insurance | `VehicleInsuranceListView`/`CreateView`/`DetailView`/`UpdateView`/`DeleteView`, create/update gated `IsMDorHODorTransportationManager` | None | P1 |
| Vehicle fines | Full CRUD + `VehicleFineMarkPaidView` + `VehicleFinePaymentValidationView`, create/update gated `IsMDorHODorTransportationManager` | None | P1 |
| Vehicle notes | Full CRUD + `VehicleNoteAcknowledgeView` (gated `IsMDorHODorTransportationManager`) + `VehicleNoteResolveView` (gated `CanResolveVehicleNote`) — acknowledgment/resolution is a workflow, not just a text field | None | P2 |
| Destination catalog | `DestinationListView`/`CreateView` — reusable destination list | Trip stores origin/destination as free text | P2 |
| Driver depth | License issue/expiry dates, `driver_status` (AVAILABLE/ASSIGNED/ON_TRIP), `is_driver_license_valid()`, `days_until_license_expiry()`, `is_available_for_trip()`, `AvailableVehiclesForTripView` (queries vehicles actually free for assignment) | Only name/license number/phone — no status, no expiry tracking, no availability query | P1 |
| Vehicle finance stats | `VehicleFinanceStatsView` — aggregated cost view per vehicle (service + insurance + fines) | None | P2 |

## New permission classes discovered (needed before most of the above can be built correctly)
`IsMDorHODorTransportationManager`, `CanManageTripCharges`, `CanCreateVehicleService`, `CanCreateTrip`, `CanCreateVehicleNote`, `CanResolveVehicleNote` — all referenced across these views. Coordinate with Module 1 Phase A's role-permission layer; several of these are transportation-specific enough that they'll need their own permission classes even after the general role-archetype system exists.

## Tenant-configuration decisions

- [ ] **Driver status field placement.** Thosmamis puts driver fields directly on `User`. Freightbase has a separate `fleet.Driver` model. This needs to be reconciled with Module 1's decision (see `01-accounts-branches.md` Phase C) — recommend keeping `fleet.Driver` separate (cleaner tenant-app boundary, since `accounts` is a shared-schema app and driver records are tenant-specific), and adding a FK from `Driver` to `User` when a driver also needs system login.
- [ ] **Contract term templates** are naturally tenant-configurable already (that's the point of `ContractTermTemplate`) — no decision needed, just port it.
- [ ] **Destination catalog vs. free text.** Decide if a structured destination list (as Thosmamis added) is worth it now or if free-text origin/destination is fine until multiple tenants show a pattern worth catalog-ing.

## Implementation checklist

**Phase A — Trip lifecycle state machine (do first — this is the load-bearing gap, everything else is secondary)**
- [ ] Design `TruckAssignment` model (trip FK, vehicle FK, driver FK, assignment_status, status history) — multi-truck-per-trip support
- [ ] Implement `start`/`deliver`/`return`/`complete`/`cancel` actions on `TripViewSet` with the same transition guards as Thosmamis (no starting an already-departed/cancelled/completed trip, no starting with zero assignments)
- [ ] Wire the truck/driver status cascade (signal or explicit service call — decide which pattern matches the rest of the codebase; signals are implicit and easy to lose track of, an explicit service function may be more debuggable for a two-person team)
- [ ] Coordinate with Module 6 (Fuel) on the checkpoint-planning and carryover-attribution integration — do not build this module's trip actions and Module 6's checkpoint models independently and try to bolt them together after
- [ ] Driver/vehicle availability queries (`AvailableVehiclesForTripView`-equivalent, `is_available_for_trip()`-equivalent)
- [ ] Tests: every invalid transition is rejected, valid transitions cascade truck/driver status correctly, starting a trip attributes fuel balance correctly

**Phase B — Vehicle compliance & service workflow**
- [ ] `VehicleInsurance` model + full CRUD, create/update gated to the transportation-manager-equivalent role
- [ ] `VehicleFine` model + CRUD + mark-paid + payment-validation
- [ ] Vehicle service model + create→verify→approve→pay workflow (not a single record — port the pipeline, not just a table)
- [ ] Vehicle notes model + acknowledge/resolve workflow with their own permission gates
- [ ] `VehicleFinanceStatsView`-equivalent aggregation
- [ ] Migration + tests per sub-feature

**Phase C — Driver depth**
- [ ] Extend `Driver`: license issue/expiry dates, `driver_status`, methods for license validity/expiry/availability (port logic from Thosmamis `User` methods)
- [ ] Tests: license expiry warnings, availability checks

**Phase D — Trip financials & contracts**
- [ ] `TripPayment` model + CRUD + confirm workflow
- [ ] `ContractTermTemplate` + `TripContractTerm` models
- [ ] `TripAdditionalCharge` + `TripAdditionalChargeVehicle` models, + cancel action (coordinate with Module 5 — these feed invoice line items)
- [ ] `TransportationExpense` model, FK'd to `cash.CashRequest` (already has a `trip` FK — reuse it directly, don't add a parallel link). Note `CashRequest.record_payment()` currently has no real fund-validation behind it at all — trip expenses won't actually be constrained by available money until Module 8's Phase 0 (branch-backed validation) lands, so sequence this after that, not before
- [ ] Destination catalog model (optional — see tenant-configuration decision)
- [ ] Tests: additional-charge-to-invoice flow, expense-to-cash-request linkage, payment-confirm flow

## Acceptance criteria
- [ ] A trip cannot be pushed into an invalid state, and valid transitions correctly cascade to truck/driver status and fuel attribution — matching Thosmamis's behavior on a parallel test case
- [ ] A vehicle's full compliance picture (insurance, fines, service history) is visible from its record
- [ ] A driver's license validity and current assignment are queryable exactly as in Thosmamis
- [ ] A trip can carry contract terms, payments, and additional charges that flow into an invoice

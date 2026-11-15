# Module 4: Fleet (Transportation) — Architecture

## 1. System context

`apps.fleet` (`Vehicle`, `Driver`) and `apps.transportation` (`Trip`, and now `TruckAssignment`) are both `TENANT_APPS`. `TruckAssignment` lives in `apps.transportation` (same app as `Trip`, not `apps.fleet`) since it's fundamentally a trip-scoped record (`trip` FK is required, `vehicle`/`driver` FKs point out to `apps.fleet`) — matches Thosmamis's own placement of `TruckTripAssignment` inside `apps.transportation` alongside `TransportationTrip`, not inside a separate vehicle-focused app. No cross-schema FK concerns: `Vehicle`, `Driver`, `Trip`, `TruckAssignment` are all tenant-scoped, all in the same schema.

**2026-08-10 correction:** until this date, `Trip`/`TruckAssignment` actually lived in `apps.operations` — a single Freightbase app that had silently merged this module's domain with Module 3's (`ClearanceFile`/`ClearanceWorkflow`), two domains Thosmamis keeps as entirely separate apps (`apps.transportation` and `apps.clearance`). The sentence above ("matches Thosmamis's own placement... inside `apps.transportation`") was true of Thosmamis only, not of Freightbase's actual app boundary at the time it was written. A cross-cutting refactor split `apps.operations` into real `apps.transportation` and `apps.clearance` apps, so the statement is now literally true here too. See `memory.md`'s dated entry and `docs/gap-closure/README.md`'s cross-module findings for the full account. `apps.fleet` was not touched by this refactor — its separation from `apps.transportation` remains a deliberate Freightbase improvement over Thosmamis (which has no such split), confirmed during this module's own Phase A re-verification; see `memory.md`.

## 2. Data model

### `Trip` (existing, `TRIP_STATUS` choices changed)
Old: `planned/assigned/in_transit/delivered/completed/cancelled`. New: `planned/in_transit/delivered/returning/completed/cancelled` — `assigned` dropped (a trip's "assigned" state is now expressed per-truck via `TruckAssignment.assignment_status`, not at the trip level — no trip-level equivalent needed), `returning` added (Thosmamis's `RETURNING` state, for the return leg between delivery and completion). `seed_demo.py`'s random-status list updated to match.

### `TruckAssignment` (new, `apps.transportation.models.assignment`)
| Field | Type | Notes |
|---|---|---|
| `trip` | FK → `transportation.Trip`, `related_name="truck_assignments"`, CASCADE | |
| `vehicle` | FK → `fleet.Vehicle`, `related_name="trip_assignments"`, PROTECT | |
| `driver` | FK → `fleet.Driver`, `related_name="trip_assignments"`, PROTECT | |
| `assignment_status` | choice: `assigned/in_transit/delivered/returned/released/cancelled`, default `assigned` | |
| `quotation_amount` | Decimal, default 0 | |
| `departure_time` / `arrival_time` / `return_time` | nullable DateTimeField | |

Deliberately simplified from Thosmamis's `TruckTripAssignment` — no horse/trailer split (Freightbase's `Vehicle` has no tractor/trailer distinction, and no tenant has asked for one), no cargo/container fields, no service/insurance/fines acknowledgment workflow (those depend on Phase B models that don't exist yet). See `rules.md` for the full reasoning. `PROTECT` on `vehicle`/`driver` (not `CASCADE`) — deleting a vehicle or driver mid-trip should be blocked, not silently orphan the assignment.

**Live-code finding, not ported:** Thosmamis's `ASSIGNMENT_STATUS` choices include `DEPARTED`, but neither `trip_views.py`'s state-transition views nor `signals.py`'s cascade logic ever actually sets an assignment to `DEPARTED` — `start` transitions `ASSIGNED` assignments directly to `IN_TRANSIT`. It's a dead choice in the live code (confirmed by reading both files, not assumed). Dropped from Freightbase's choices — see `memory.md`.

### `Driver` (extended)
New: `driver_status` (choice: `available/assigned/on_trip`, default `available`) — mirrors `Vehicle.operational_status`'s existing choice set (which already had `available/assigned/on_trip/maintenance/out_of_service` before this module touched it, no change needed there). New method `is_available_for_trip()` on both `Driver` and `Vehicle`: `driver_status`/`operational_status` == `available` and `status` == `active`.

**Phase C (2026-08-11):** added `license_issued_date`/`license_expiry_date` + `is_driver_license_valid()`/`days_until_license_expiry()`/`get_driver_license_status()`, matching Thosmamis's live `accounts.User` fields/methods exactly (confirmed real — an earlier, wrong-repo pass concluded this feature didn't exist anywhere and built nothing; see `rules.md`). `is_available_for_trip()` intentionally left unchanged — Thosmamis's own live version has this exact check present but explicitly disabled, a real current product decision, not a gap.

### `VehicleInsurance`, `VehicleFine`, `ServiceType`/`VehicleService`, `VehicleNote` (new, Phase B, 2026-08-11 — `apps.fleet.models`)
Five models, not one merged one (correcting an earlier wrong-repo pass — see `rules.md`), each confirmed live in `thosmamis_backend`:

| Model | Key fields | Workflow |
|---|---|---|
| `VehicleInsurance` | `vehicle`, `insurance_type`, `policy_number`, `insurance_start/expiry_date`, `insurance_amount`, `is_paid` | `mark_paid()` — no branch debit, matches Thosmamis's own plain-boolean design |
| `VehicleFine` | `vehicle`, `fine_number`, `fine_amount`, `fine_status`, `payment_status`, `branch` | `process_payment()` — real branch debit |
| `ServiceType` | `name`, `code` | tenant-configurable catalog |
| `VehicleService` | `vehicle`, `service_types` (M2M), `service_cost`, `is_verified`, `approval_status`, `payment_status` | `verify()` → `approve()`/`reject()` → `process_payment()` (partial-payment-capable) |
| `VehicleNote` | `vehicle`, `category`, `priority`, `resolution_status` | `acknowledge()` → `mark_resolved()` |

`VehicleFine.process_payment()`/`VehicleService.process_payment()` both debit a real `Branch` balance via `select_for_update`/`BranchTransaction`, following `CashRequest.process_payment()`'s already-proven pattern (Module 8) rather than Thosmamis's actual mechanism (a generic signal-driven `BranchPaymentMixin`/`TranchePaymentMixin`). Not ported: multi-vehicle linking tables (`VehicleServiceItem`, `VehicleNoteItem`), the separate acknowledgment/reply-trail table (`VehicleNoteAcknowledgment`), and `TruckAssignment`'s service/insurance/fines acknowledgment-override fields (a self-contained follow-on, not built this pass) — see `rules.md`.

## 3. Data-flow maps (RULES.md §4 template)

### Trip lifecycle transitions (`start`/`deliver`/`return`/`complete`/`cancel`)
- **Source:** `POST /api/v1/trips/{id}/{action}/` via `TripViewSet`
- **Used by:** `apps/transportation/services/trip_lifecycle.py` — one function per action, each the single choke point for that transition (matches the `Branch.update_balance()`/`CashRequest.process_payment()` pattern already established in Modules 1/8: one function owns the state change + cascade, views never mutate status directly)
- **Altered by:** `Trip.trip_status`, `TruckAssignment.assignment_status` (bulk, for every non-terminal assignment on the trip), `Vehicle.operational_status`/`Driver.driver_status` (cascaded per-assignment, only for assignments whose vehicle/driver has no *other* active assignment — mirrors Thosmamis's signal's own "other active assignments" check)
- **Final destination:** `transportation_trip`, `transportation_truckassignment`, `fleet_vehicle`, `fleet_driver` tables, tenant schema
- **Tenant isolation check:** all four tables tenant-scoped by schema; confirmed by test (two tenants running the same trip-reference lifecycle independently, no cross-tenant leakage in vehicle/driver status)

### TruckAssignment create
- **Source:** `POST /api/v1/truck-assignments/` via `TruckAssignmentViewSet`
- **Used by:** trip lifecycle transitions above (an assignment must exist before `start` can succeed)
- **Altered by:** `TruckAssignmentViewSet.perform_create` calls the same cascade function transitions use, so a freshly created assignment immediately sets its vehicle/driver to `assigned` — matches Thosmamis's `post_save` signal firing on creation too
- **Final destination:** `transportation_truckassignment` table, tenant schema
- **Tenant isolation check:** FK to tenant-scoped `Trip`/`Vehicle`/`Driver` + tenant schema; confirmed by test

### VehicleFine.pay / VehicleService.verify/approve/pay (Phase B)
- **Source:** `POST /api/v1/vehicle-fines/{id}/pay/`, `POST /api/v1/vehicle-services/{id}/{verify|approve|reject|pay}/`
- **Used by:** `pay` reads `approval_status`(service)/`payment_status`/`fine_status` to gate; `compliance_summary` (below) reads every service/insurance/fine for a vehicle
- **Altered by:** the model methods described in §2 above — same one-function-owns-the-mutation shape as `trip_lifecycle.py`/`CashRequest`
- **Final destination:** `fleet_vehiclefine`/`fleet_vehicleservice` tables; `branches_branch.balance_<currency>`; `branches_branchtransaction` (new row)
- **Tenant isolation check:** all tenant-scoped by schema; `Branch.objects.select_for_update().get(pk=branch.pk)` only ever resolves within the requesting tenant's own schema — confirmed by cross-tenant isolation tests

### VehicleService.compliance_summary (Phase B)
- **Source:** `GET /api/v1/vehicle-services/compliance_summary/?vehicle={id}`
- **Used by:** the Phase B acceptance criterion ("a vehicle's full compliance picture is visible from its record") — a live aggregation across all three real compliance models for one vehicle
- **Altered by:** nothing — read-only aggregation
- **Final destination:** response body only, not persisted
- **Tenant isolation check:** each underlying queryset (`VehicleService`/`VehicleInsurance`/`VehicleFine`) is tenant-scoped like every other endpoint in this program

### DriverViewSet.license_expiring (Phase C)
- **Source:** `GET /api/v1/drivers/license_expiring/`
- **Used by:** visibility only — a fleet manager's compliance dashboard; does not gate trip-assignment creation (see §2's `is_available_for_trip()` note)
- **Altered by:** nothing — read-only, filters `license_expiry_date <= today + 30 days`
- **Final destination:** response body only, not persisted
- **Tenant isolation check:** `DriverViewSet.get_queryset()` is tenant-scoped like every other endpoint in this program

## 4. Coupling point for Module 6 (Fuel Management) — built (2026-08-12)

Thosmamis's `TripStartView` calls `assignment.attribute_balance_to_trip(user, notes=...)` for every assignment right after setting `trip_status = 'IN_PROGRESS'` — a ledger-only carryover of each truck's fuel balance onto the trip, no balance mutation. Its `TripCompleteView` runs a **fuel completion gate** before allowing completion: blocks if any `FuelConsumptionCheckpoint` on the trip is still open (`to_odometer_reading` unset), or if a truck has fuel attributed but zero consumption recorded — unless the caller passes `force_complete=true` with an `override_reason`, which gets appended to `trip.special_instructions`.

**Built:** both hooks now live in `apps/transportation/services/trip_lifecycle.py`'s `start_trip()` and `complete_trip()` functions, exactly where this section said they would. `Trip.special_instructions` was added as part of this work. See Module 6's `docs/gap-closure/modules/06-fuel-management/phases.md` (Phase D, checkpoint half chunk 2) and `memory.md` for the implementation pass; one deliberate deviation from Thosmamis noted there — Freightbase's guard raises a plain-string `ValueError` (this program's established pattern) rather than porting Thosmamis's structured JSON `blockers` array.

## 5. Data model (Phase D, 2026-08-11)

### `TripPayment` (new)
Client payment against a trip — advance/partial/final/adjustment. `payment_status` (pending/received/confirmed/cancelled); `save()` auto-sets `received_date` when status moves to received/confirmed. `confirm()` — single choke point, rejects confirming a cancelled or already-confirmed payment. Create/update/delete/confirm gated `can_manage_trip_financials` (Owner/Admin/HOD/Finance).

### `TripAdditionalCharge` + `TripAdditionalChargeVehicle` (new)
Ad-hoc billable charge (Detention/Demurrage/Border Delay/Storage/Other), created exclusively through `apps.transportation.services.trip_charge_service.create_trip_charge()` — never directly via the model manager — because creation must also create the mirrored `finance.InvoiceLineItem` (`InvoiceLineItem.additional_charge`, added this phase — see Module 5's `architecture.md` §4, no longer deferred) and recompute the target invoice. `cancel(user, reason)` reverses both: voids the mirrored line item, recomputes the invoice, appends a timestamped reason to `notes`. `TripAdditionalChargeVehicle` is record-keeping only (which additional trucks were held together) — the charge `amount` is never split across them. Both create and cancel gated `can_manage_trip_financials`.

### `ContractTermTemplate` + `TripContractTerm` (new)
Dashboard-editable default contract terms (`ContractTermTemplate`, gated `can_manage_trip_financials` to manage, open to read) and per-trip terms (`TripContractTerm`, open to any tenant member to create/list — no Thosmamis view exists for either, see `rules.md`). `TripContractTermSerializer.create()` snapshots the template's `contract_term` text at creation time rather than storing a live reference only — editing a template later doesn't retroactively change an already-created trip's contract.

### `Destination` (new)
A canonical destination catalog, additive alongside `Trip.destination`'s existing free-text field — not (yet) a required FK, matching the flat file's still-undecided tenant-configuration note.

### `TransportationExpense` (new)
A normalized, trip/truck-scoped read view of a `cash.CashRequest` disbursement — `cash_request` is a required `OneToOneField`, so the money movement itself stays owned by `CashRequest.process_payment()` (Module 8); this model only mirrors the amounts/status for trip-level reporting. `sync_from_cash_request()` re-pulls `amount_requested`/`amount_approved`/`currency`/`operational_status` from the linked request — `assignment` stays caller-set (see `rules.md`). `mark_paid()` is a simple status setter for cases outside the normal cash-request sync path.

## 6. Data-flow maps, Phase D (RULES.md §4 template)

### create_trip_charge / TripAdditionalCharge.cancel
- **Source:** `POST /api/v1/trip-additional-charges/`, `POST .../{id}/cancel/`
- **Used by:** nothing downstream yet
- **Altered by:** `apps.transportation.services.trip_charge_service.create_trip_charge()` (charge + mirrored `InvoiceLineItem`, one atomic block), `TripAdditionalCharge.cancel()` (voids the line item, recomputes the invoice)
- **Final destination:** `transportation_tripadditionalcharge`, `transportation_tripadditionalchargevehicle`, `finance_invoicelineitem`, `finance_invoice` tables, tenant schema
- **Tenant isolation check:** all tenant-scoped by schema; confirmed by test

### TransportationExpense.sync_from_cash_request
- **Source:** `POST /api/v1/transportation-expenses/{id}/resync/` (also called once automatically on create)
- **Used by:** trip-level expense reporting (read-only aggregation, not built this phase beyond the model/viewset itself)
- **Altered by:** `TransportationExpense.sync_from_cash_request()` — reads `cash.CashRequest`, writes only this model's own snapshot fields; never touches the `CashRequest` or its branch balance
- **Final destination:** `transportation_transportationexpense` table, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; the linked `CashRequest` is resolved via a plain FK already confirmed tenant-scoped in Module 8

### Trip number allocation (2026-11-14 — number + year, counter-backed)
- **Source:** `Trip.save()`, on every create. `trip_number`, `trip_year` and `reference` are `editable=False` and read-only on `TripSerializer`. An import may pass `trip_number`/`trip_year` explicitly; they are kept as given.
- **Used by:** `apps.sequences.services.next_number("trip", year)` reads and locks the tenant's `NumberSequence` row for (`trip`, year). Year is the departure year, or `timezone.localdate().year` when no departure date is set. The first time a year is used the row starts from `Trip.highest_number_used(year)` (all trips, deleted included).
- **Altered by:** 1. `sequences_numbersequence.last_value` +1 (row locked until the transaction ends). 2. `transportation_trip` insert with `trip_number`, `trip_year`, `reference` (`"001/2026"`) in the same transaction — a failed insert rolls the counter back.
- **Final destination:** `reference` is what the trips list, search (`?search=002/2026`), cash requests, fuel attribution notes and the analytics export show; `trip_year` is a list filter.
- **Tenant isolation check:** the counter row lives in the tenant's own schema — `test_tenants_number_their_own_trips`. Uniqueness is the database's: `trip_number_unique_per_year` and the unique `reference`.


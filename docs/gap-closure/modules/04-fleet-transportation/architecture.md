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

## 4. Coupling point for Module 6 (Fuel Management) — documented, not built

Thosmamis's `TripStartView` calls `assignment.attribute_balance_to_trip(user, notes=...)` for every assignment right after setting `trip_status = 'IN_PROGRESS'` — a ledger-only carryover of each truck's fuel balance onto the trip, no balance mutation. Its `TripCompleteView` runs a **fuel completion gate** before allowing completion: blocks if any `FuelConsumptionCheckpoint` on the trip is still open (`to_odometer_reading` unset), or if a truck has fuel attributed but zero consumption recorded — unless the caller passes `force_complete=true` with an `override_reason`, which gets appended to `trip.special_instructions`.

**When Module 6 is built:** both hooks belong in `apps/transportation/services/trip_lifecycle.py`'s `start_trip()` and `complete_trip()` functions, called right where these bullet points sit in the current implementation (see the functions' bodies — the insertion points are marked with a comment referencing this section). Do not build Module 6's checkpoint models first and bolt the hook on after without re-reading this module's `start_trip()`/`complete_trip()` to confirm the insertion points are still accurate.

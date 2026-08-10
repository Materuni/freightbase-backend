# Module 4: Fleet (Transportation) — Module-Specific Rules

Adds to (never weakens) the program-wide `../../RULES.md`.

## Explicit vs. implicit cascades

`TruckAssignment` status changes cascade to `Vehicle.operational_status`/`Driver.driver_status` via an explicit function call (`apps/operations/services/trip_lifecycle.py`), never a Django signal. Thosmamis uses `post_save`/`pre_delete` signals for this; the flat file's own Phase A checklist already flagged this as an open decision ("signals are implicit and easy to lose track of, an explicit service function may be more debuggable for a two-person team") and Module 1 Phase C settled the same question the same way for balance mutations. Consistency across the codebase matters more here than matching Thosmamis's literal mechanism — a future developer reading `trip_lifecycle.py` should see the entire cascade in one place, not have to know a signal exists elsewhere.

## `TruckAssignment` scope — what was deliberately left out of Phase A

Thosmamis's `TruckTripAssignment` is a much richer model than what Phase A ports: horse/trailer split (a "truck unit" is two vehicles), cargo type/weight/rate-per-tonne, container type/number, and three separate acknowledgment sub-workflows (service/insurance/fines — each with its own `_acknowledged`/`_acknowledgment_reason`/`_acknowledged_by`/`_acknowledged_at` quartet of fields). None of this is ported in Phase A:

- **Horse/trailer split** — Freightbase's `Vehicle` model has no tractor/trailer distinction, and nothing in this program's audit found a Freightbase tenant need for one. If a real requirement surfaces, it's a `Vehicle`-model change (add a `vehicle_role`/`trailer` FK), not a `TruckAssignment` change — don't build it into the assignment model preemptively.
- **Cargo/container fields** — genuinely useful data, but not called for by the flat file's own (already-audited-down) Phase A scope, which only asks for "trip FK, vehicle FK, driver FK, assignment_status, status history." Adding it now would be scope creep beyond what was actually planned.
- **Service/insurance/fines acknowledgment** — these exist in Thosmamis specifically because `VehicleService`/`VehicleInsurance`/`VehicleFine` (Phase B models) can make a vehicle "invalid" for a trip, and the acknowledgment lets a user proceed anyway with a recorded reason. Freightbase has none of those Phase B models yet — there's nothing to acknowledge around. Add these fields together with Phase B, not before.

## Trip status choices — sequencing note

`Trip.TRIP_STATUS` changed from `planned/assigned/in_transit/delivered/completed/cancelled` to `planned/in_transit/delivered/returning/completed/cancelled`. This is a values change on an existing field, not a new field — `seed_demo.py` and any fixture/analytics code referencing the old `"assigned"` value needed updating in the same pass (see `memory.md` for what was checked). If any other code outside this session's read touches `trip_status == "assigned"` directly (rather than through `TruckAssignment.assignment_status`), it will silently stop matching anything — grep for it before assuming this change is fully absorbed if picking this module back up later.

## Permission note

No new archetype was added for this module (see `design.md` §4) — `cancel` reuses `IsOwnerOrHOD` from Module 1 rather than inventing a "transportation manager" role. Revisit only if Phase B or C introduce a second or third gate that would actually benefit from a dedicated archetype; one single-purpose gate doesn't justify the added complexity of a new role concept.

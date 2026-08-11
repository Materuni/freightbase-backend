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

**Phase B reused this same gate** for `VehicleInsurance` create/update, and for `VehicleService`/`VehicleFine`'s approve/pay/verify actions — consistent with this note, not a new decision.

## A note on the reference repo (2026-08-11)

Phase B was built once against the wrong local Thosmamis checkout (`Backend/thosma-mis`, a stale, differently-remoted repo sitting alongside the correct one), reverted entirely, and redone against the correct repo (`Backend/thosmamis_backend`). See Module 3's `rules.md` for the fuller account and the durable memory note (`thosmamis_reference_repo.md`) — this module's Phase A predates the mistake and was already built against the correct repo, untouched by the revert.

## Decision: Phase B ported five standalone models, not one merged model (correcting a wrong-repo first pass)

A first pass at this phase, built against the wrong repo, concluded `VehicleInsurance`/`VehicleFine` weren't real (insurance was assumed to be one type-choice inside a generic expense model) and that `VehicleFine`/`VehicleNote` didn't exist in Thosmamis at all. Re-verified against the correct repo: all five are real, live, separate models (`VehicleInsurance`, `VehicleFine`, `ServiceType`+`VehicleService`, `VehicleNote`) with real, distinct workflows — `apps/transportation/models/insurance.py`, `fine.py`, `service.py`, `note.py`. Ported each as its own Freightbase model (`apps.fleet`) rather than the merged single-model shape the wrong-repo pass built. Simplifications made deliberately, not from a factual gap: multi-vehicle linking tables (`VehicleServiceItem`, `VehicleNoteItem`) and the separate acknowledgment/reply-trail table (`VehicleNoteAcknowledgment`) not ported — secondary conveniences for linking one record to several vehicles or threading replies, beyond what this phase's core "compliance is visible and actionable" goal needs. `VehicleInsurance`'s daily/weekly/monthly notification-cadence helper methods not ported either — there's no notification-scheduling service yet to call them.

## Not built this phase: `TruckAssignment`'s service/insurance/fines acknowledgment fields

Phase A's own scope note above ("Add these fields together with Phase B, not before") anticipated that Phase B would also add the acknowledgment quartet (`_acknowledged`/`_acknowledgment_reason`/`_acknowledged_by`/`_acknowledged_at`, once per compliance dimension) to `TruckAssignment`, letting a coordinator proceed with a truck assignment despite an invalid service/insurance/fine record, with a recorded override reason — matching Thosmamis's real `TruckTripAssignment` fields. Not built this pass: the five compliance models themselves (the larger, harder-to-get-wrong piece) were the priority, and wiring them into trip-assignment creation as a soft-block-with-override is a self-contained follow-on that doesn't require redoing anything built here. Revisit as a small, scoped addition to `TruckAssignmentViewSet.create`/`trip_lifecycle.create_assignment` — check the vehicle's live `VehicleInsurance.is_valid()`/open `VehicleFine`s/service `next_service_due_date`, block by default, add an acknowledgment path if a real tenant need for proceeding anyway surfaces.

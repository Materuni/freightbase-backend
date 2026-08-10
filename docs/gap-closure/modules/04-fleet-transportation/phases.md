# Module 4: Fleet (Transportation) — Phases

This is the authoritative, checkbox-driven implementation tracker for this module. See `../../RULES.md` §3 for what "done" requires for each phase before moving to the next.

## Verification checklist (completed before Phase A — see RULES.md §1)

- [x] Re-verification pass 2026-08-10: `git log` checked for `apps/fleet`/`apps/operations` (Freightbase) — no drift since the flat file's audit.
- [x] Read Thosmamis's `apps/transportation/models/trip.py` (1731 lines — read the class/method index in full, then the `TruckTripAssignment` field block and the trip-level financial-aggregation methods in detail), `views/trip_views.py` (1281 lines — read every state-transition view: `TripStartView`, `TripDeliverView`, `TripReturnView`, `TripCompleteView`, `TripCancelView`, plus the truck-assignment CRUD views' index), and `signals.py` in full (the truck/driver status cascade, both the assignment-level and trip-level signals).
- [x] Confirmed Freightbase's current `Trip`/`Vehicle`/`Driver` models and `TripViewSet`/`VehicleViewSet`/`DriverViewSet` match the flat file's characterization — bare CRUD, no lifecycle actions, `trip_status` freely PATCHable.
- [x] Found a real discrepancy between Thosmamis's code and its own comments (see `architecture.md` §2, `design.md` §2) — not a doc-vs-code drift, a comment-vs-code drift inside Thosmamis itself. Documented and corrected in this module's design rather than silently ported.
- [x] Logged in `memory.md`

## Phase A — Trip lifecycle state machine
**Status:** complete (2026-08-10)
**Depends on:** nothing new (Module 1's role layer, already complete, covers the one gate this phase needs)

- [x] `TruckAssignment` model (trip/vehicle/driver FK, assignment_status, departure/arrival/return timestamps, quotation_amount) — simplified from Thosmamis, see `architecture.md` §2 / `rules.md` — `apps/operations/models/assignment.py`
- [x] `Trip.TRIP_STATUS` choices updated (`assigned` dropped, `returning` added) — `seed_demo.py` updated to match
- [x] `Driver.driver_status` field + `is_available_for_trip()` on `Driver` and `Vehicle` — pulled forward from Phase C, see `prd.md` §2
- [x] `apps/operations/services/trip_lifecycle.py`: `start_trip`/`deliver_trip`/`mark_returning`/`complete_trip`/`cancel_trip`, each the single choke point for its transition + cascade — exhaustive allow-list guards per `design.md` §2 (tightened vs. Thosmamis's literal deny-list guards); `sync_vehicle_and_driver_status`/`create_assignment` shared helpers
- [x] `TripViewSet` actions wired to the service functions (`trip_status` now read-only on `TripSerializer` — the gap this phase exists to close is closed by removing the writable path, not just adding actions alongside it); `TruckAssignmentViewSet` (create validates vehicle/driver availability, `assignment_status` read-only)
- [x] `VehicleViewSet.available`/`DriverViewSet.available` list actions
- [x] Migration (`fleet.0002_driver_driver_status`, `operations.0003_trip_cancellation_reason_alter_trip_trip_status_and_more`) + admin registration
- [x] Tests: every invalid transition rejected (one per table row in `design.md` §2, including the tightened start-from-`delivered` regression guard), every valid transition's cascade verified (vehicle/driver status, assignment status, timestamps), zero-assignment start guard, "other active assignment" cascade-skip case, cross-tenant isolation, cancel-permission gate (owner allowed, staff denied) — `apps/operations/tests/test_trip_lifecycle.py`, 18 tests, full suite 149/149 passing
- [x] Data flow documented in `architecture.md` §3 — confirmed accurate against the built implementation

## Phase B — Vehicle compliance & service workflow (not started)
**Status:** not started
**Depends on:** nothing new — independent of Phase A, could be built in parallel by a second developer

- [ ] `VehicleInsurance` model + full CRUD, create/update gated to an MD/HOD-equivalent
- [ ] `VehicleFine` model + CRUD + mark-paid + payment-validation
- [ ] Vehicle service model + create→verify→approve→pay workflow (port the pipeline, not just a table — see flat file `docs/gap-closure/modules/04-fleet-transportation.md` for Thosmamis's `VehicleServiceCreateView`/`VerifyView`/`ApproveView`/`PaymentValidationView`/`PaymentView` shape)
- [ ] Vehicle notes model + acknowledge/resolve workflow
- [ ] Vehicle finance stats aggregation (service + insurance + fines per vehicle)
- [ ] Migration + tests per sub-feature

## Phase C — Driver depth beyond availability (not started)
**Status:** not started
**Depends on:** Phase A (`driver_status` already added there — this phase extends the model, doesn't introduce the field)

- [ ] Extend `Driver`: license issue/expiry dates, `is_driver_license_valid()`, `days_until_license_expiry()` (port logic from Thosmamis's `User` methods, adapted to `fleet.Driver`)
- [ ] Tests: license expiry warnings, availability checks incorporating license validity

## Phase D — Trip financials & contracts (not started)
**Status:** not started, partially blocked
**Depends on:** Phase A (trip lifecycle must exist first); Module 5 (Finance/Payroll) for the additional-charges-to-invoice flow specifically — confirmed 🔴 not started via `README.md`, same block as Module 2 Phase B

- [ ] `TripPayment` model + CRUD + confirm workflow (not blocked — self-contained)
- [ ] `ContractTermTemplate` + `TripContractTerm` models (not blocked — self-contained, naturally tenant-configurable)
- [ ] `TripAdditionalCharge` model + cancel action — buildable now; the "feeds an invoice line item" half is blocked on Module 5
- [ ] `TransportationExpense` model, FK'd to `cash.CashRequest`'s existing `trip` FK (Module 8 is complete, this link is not blocked)
- [ ] Destination catalog model (optional — see flat file's tenant-configuration note, still undecided)
- [ ] Tests: payment-confirm flow, expense-to-cash-request linkage; invoice-flow test deferred until Module 5 exists

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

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

## Phase B — Vehicle compliance & service workflow (complete 2026-08-11)
**Status:** complete (2026-08-11)
**Depends on:** nothing new — independent of Phase A, could be built in parallel by a second developer

- [x] `VehicleInsurance` model + full CRUD, create/update gated to an MD/HOD-equivalent — confirmed live in `thosmamis_backend`'s `apps/transportation/models/insurance.py` as its own real model (an earlier, wrong-repo pass at this phase concluded it wasn't separate from a generic expense model — wrong, see `rules.md`). `is_expired`/`is_valid`/`days_until_expiry`/`get_expiry_warning_level` ported; the daily/weekly/monthly notification-cadence helpers not ported (no notification-scheduling service exists yet to consume them)
- [x] `VehicleFine` model + CRUD + mark-paid + payment-validation — confirmed live and real (zero evidence of this in the wrong repo checked the first time). `process_payment()` does a real `Branch` debit via `select_for_update`, matching `CashRequest`'s pattern rather than Thosmamis's actual generic-signal mechanism
- [x] Vehicle service model + create→verify→approve→pay workflow — confirmed live as `ServiceType`/`VehicleService`, and the pipeline genuinely has a verify step (an earlier, wrong-repo pass concluded it was only two steps — wrong). `verify()`/`approve()`/`reject()`/`process_payment()` (real branch debit, partial-payment-capable) ported as model methods
- [x] Vehicle notes model + acknowledge/resolve workflow — confirmed live as `VehicleNote`, with a genuine `resolution_status` state machine (open → acknowledged → resolved) — an earlier, wrong-repo pass concluded this model didn't exist anywhere. Multi-vehicle linking and the separate acknowledgment/reply-trail table not ported — see `rules.md`
- [x] Vehicle finance stats aggregation — `VehicleServiceViewSet.compliance_summary`, spanning all three real models (service/insurance/fines) for one vehicle — simpler than a first, wrong-repo draft's single-model rollup, but for the right reason this time (three real models, not one merged one)
- [x] Migration (`fleet.0003_servicetype_vehiclefine_vehicleinsurance_vehiclenote_and_more`) + tests — `apps/fleet/tests/test_vehicle_compliance.py`, 17 tests (insurance create-gate positive/negative, expiry-warning-level computation, mark-paid; fine payment with real branch-debit verification, payment gate, double-payment guard; the full verify→approve→pay service chain, payment-before-approval guard, partial payment, `next_service_due_date` computation, service-type CRUD; note acknowledge→resolve chain, double-resolve guard, unrestricted note creation; the cross-model compliance summary; cross-tenant isolation) — full suite within `apps/fleet/`: 17/17 passing (plus Phase A's existing tests, unaffected)

## Phase C — Driver depth beyond availability (complete 2026-08-11)
**Status:** complete (2026-08-11)
**Depends on:** Phase A (`driver_status` already added there — this phase extends the model, doesn't introduce the field)

- [x] Extend `Driver`: license issue/expiry dates, `is_driver_license_valid()`, `days_until_license_expiry()` — confirmed live on `thosmamis_backend`'s `accounts.User` (drivers are `User` rows there): `driver_license_number`/`_issued_date`/`_expiry_date` + exactly these two method names, plus a third, `get_driver_license_status()`, also ported. **Directly contradicts an earlier, wrong-repo pass at this phase, which concluded Thosmamis has no license-tracking concept anywhere and built nothing.**
- [x] Tests: license expiry warnings — `apps/fleet/tests/test_driver_license.py`, 7 tests. "Availability checks incorporating license validity" — re-verified and **deliberately not wired in**: Thosmamis's own live `User.is_available_for_trip()` has the exact same check explicitly commented out (`# License validation disabled for now: # and self.is_driver_license_valid()`) — a real, current Thosmamis product decision, not a Freightbase gap. `Driver.is_available_for_trip()` left unchanged, matching that. Full suite within `apps/fleet/` + `apps/transportation/`: 42/42 passing

## Phase D — Trip financials & contracts (not started)
**Status:** not started, partially blocked
**Depends on:** Phase A (trip lifecycle must exist first). **2026-08-11 update:** Module 5 (Finance/Payroll) Phase A is now done — `finance.Invoice`/`InvoiceLineItem` are real, with `InvoiceLineItem.truck_assignment` already wired. The remaining block is narrower than previously documented: `InvoiceLineItem.additional_charge` (→ `TripAdditionalCharge`) and a `Payment`/trip-payment link (→ `TripPayment`) still need this phase's models to exist first — see Module 5's `architecture.md` §4 for the exact insertion points on the Invoice side.

- [ ] `TripPayment` model + CRUD + confirm workflow (not blocked — self-contained)
- [ ] `ContractTermTemplate` + `TripContractTerm` models (not blocked — self-contained, naturally tenant-configurable)
- [ ] `TripAdditionalCharge` model + cancel action — buildable now; once it exists, add the `InvoiceLineItem.additional_charge` OneToOne on the Module 5 side (re-read Module 5's `architecture.md`/`rules.md` first — Thosmamis's version structurally skips quotation-sync recompute for charge-mirror line items, a distinction that must be preserved)
- [ ] `TransportationExpense` model, FK'd to `cash.CashRequest`'s existing `trip` FK (Module 8 is complete, this link is not blocked)
- [ ] Destination catalog model (optional — see flat file's tenant-configuration note, still undecided)
- [ ] Tests: payment-confirm flow, expense-to-cash-request linkage, invoice-line-item-from-additional-charge flow now that Module 5 Phase A exists to test it against

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

# Module 4: Fleet (Transportation) — PRD

**Status:** 🟡 Partial — Phases A (trip lifecycle state machine), B (vehicle compliance/service), and C (driver license depth) complete; Phase D (trip financials/contracts) not started
**Last verified against live code:** 2026-08-10 (Phase A) / 2026-08-11 (Phases B, C), re-verification passes against `thosmamis_backend` (the correct reference repo — Phases B and C were each checked once against a different, stale, differently-remoted local repo and fully redone; see `rules.md`). Phase A: `trip.py` (1731 lines), `trip_views.py` (1281 lines), `signals.py` read directly. Phase B: `apps/transportation/models/insurance.py`, `fine.py`, `service.py`, `note.py` read in full. Phase C: `accounts/models/user.py`'s driver-license fields/methods and `is_available_for_trip()` read in full.

## 1. Why this module matters

Freightbase's `Trip` today is a bare record: `trip_status` is a field anyone can `PATCH` to any value via the standard `ModelViewSet` update, with no transition validation and no side effects. Thosmamis's trip is a real state machine — starting a trip, delivering it, returning it, completing it, or cancelling it each enforce valid preconditions and cascade real consequences (truck/driver availability status, in Thosmamis also fuel balance attribution). This is the single largest surface-area gap in the whole gap-closure program found so far (per `README.md`'s cross-module findings) — bigger than the missing side-models (insurance, fines, contracts) the original models-only pass focused on.

This module is also unusually tightly coupled to Module 6 (Fuel Management) — in Thosmamis, fuel checkpoint planning and carryover attribution are embedded directly inside the trip lifecycle views, not a separate feature bolted on. Building this module's state machine now, and Module 6 independently later, without keeping that coupling point documented, risks the two modules diverging in ways that are expensive to reconcile.

## 2. Scope

**In scope for this round of work (Phase A only):**
- `TruckAssignment` model — multi-truck-per-trip support, simplified from Thosmamis's `TruckTripAssignment` (no horse/trailer split, no cargo/container/service-acknowledgment fields — see `rules.md` for why those are out of scope, not forgotten)
- Trip lifecycle actions: `start`/`deliver`/`return`/`complete`/`cancel`, with transition guards **tightened** beyond Thosmamis's literal implementation (see `design.md` §2 — a real latent gap was found in Thosmamis's own guard logic during re-verification)
- Explicit vehicle/driver status cascade (a service function, not a Django signal — see `rules.md` for why)
- Driver/vehicle availability: pulled the minimum needed from Phase C forward — `Driver.driver_status` + `is_available_for_trip()` on both `Driver` and `Vehicle` (the field the cascade needs to exist for Phase A to make sense at all)
- Full test coverage: every invalid transition rejected, every valid transition's cascade verified, cross-tenant isolation

**Explicitly out of scope for this round (tracked, not forgotten):**
- **Fuel checkpoint integration** (`TripFuelSummaryView`, checkpoint planning/bulk-create, carryover recalculation, the fuel-completion gate on `complete`) — genuinely blocked until Module 6 (Fuel Management) exists; per the master build order, Module 6 comes after this module. Do not build placeholder fuel logic — document the integration point precisely (`design.md` §4) so Module 6's build doesn't have to rediscover it.
- Phase B (vehicle insurance/fines/service pipeline/notes), Phase C (driver license depth), Phase D (trip payments/contracts/additional charges) — see `phases.md`, each has its own dependency notes.
- Trip additional charges → `finance.Invoice` line items (Phase D item) — **2026-08-11 update:** Module 5 Phase A now exists (`Invoice`/`InvoiceLineItem` real, `InvoiceLineItem.truck_assignment` already wired); the remaining block is narrower — `TripAdditionalCharge`/`TripPayment` need to exist on this module's side first, then `InvoiceLineItem.additional_charge`/a payment link get added on Module 5's side. See this module's `memory.md`.

## 3. User stories

- As a transportation coordinator, I need to start a trip only when it has at least one truck assigned, so that an empty trip can't be marked in-progress by mistake.
- As a transportation coordinator, I need a trip's status changes to automatically update the vehicles' and drivers' availability, so that I don't have to manually track which trucks are free.
- As an MD/HOD, I need to cancel a trip and have all its assignments release back to available automatically, so that cancelling doesn't leave trucks stuck in a stale "assigned" state.
- As a fleet manager, I need a vehicle's insurance, fines, and service history visible from its record, so that compliance gaps are caught before a trip, not after. (Phase B)
- As a fleet manager, I need a driver's license expiry visible, so that renewals can be tracked — but not blocking on it at trip-assignment time, matching Thosmamis's own current, deliberate choice. (Phase C)
- (Phase D, deferred) As a fleet manager, I need a trip to carry contract terms, payments, and additional charges.

## 4. Acceptance criteria

- [x] A trip cannot be pushed into an invalid state; every transition enforces its precondition exhaustively (Phase A tightens this beyond Thosmamis's own guard logic — see `design.md` §2). (Phase A)
- [x] Valid transitions correctly cascade to vehicle/driver status (available ↔ assigned ↔ on_trip). (Phase A)
- [x] Cross-tenant isolation holds for `TruckAssignment` (structural, same guarantee as every other tenant-scoped model in this program). (Phase A)
- [x] A vehicle's full compliance picture (insurance, fines, service history) is visible from its record. (Phase B — `VehicleServiceViewSet.compliance_summary`, spanning all three real models)
- [x] Every vehicle fine/service payment debits a real branch balance atomically, never a status flag alone. (Phase B — same fund-validation discipline Module 8 established)
- [x] A driver's license validity is queryable exactly as in Thosmamis. (Phase C — including matching Thosmamis's own choice to not gate trip-assignment availability on it, confirmed live rather than assumed)
- [ ] (Phase D, deferred) A trip can carry contract terms, payments, and additional charges that flow into an invoice.

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 (role layer) | Cancel action needs an MD/HOD-equivalent gate | Met — `IsOwnerOrHOD` reused as-is |
| Module 1 (Branch) | Phase D's expense linkage reuses `cash.CashRequest`'s existing `trip` FK | Met, not used this phase |

| Blocks | Why |
|---|---|
| Module 6 (Fuel Management) | Checkpoint planning/carryover attribution is one integrated feature split across both docs — see `design.md` §4 |
| Module 5 (Finance/Payroll), Phase D of this module | Additional-charges-to-invoice flow — `finance.Invoice`/`InvoiceLineItem` now exist (Module 5 Phase A); remaining link needs this phase's `TripAdditionalCharge`/`TripPayment` to exist first |

## 6. Success metrics

- Zero instances of a trip or assignment reaching an inconsistent state (e.g. a trip `COMPLETED` with an assignment still `IN_TRANSIT`) — verified by the transition-guard test suite, not just manual QA.
- Zero vehicles/drivers left stuck in `assigned`/`on_trip` after their trip is cancelled or completed.

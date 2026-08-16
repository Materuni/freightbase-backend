# Module 4: Fleet (Transportation) — Design

## 1. API surface (Phase A)

`TripViewSet` (existing, extended): standard CRUD unchanged, plus five new actions —
`POST /trips/{id}/start/`, `/deliver/`, `/return/`, `/complete/`, `/cancel/` (`cancel` accepts an optional `reason` field). Named `mark_returning` on the Python side (`return` is a reserved word) with `url_path="return"` so the URL still reads `/return/`.

`TruckAssignmentViewSet` (new): standard `ModelViewSet` at `/api/v1/operations/truck-assignments/`, filterable by `trip` and `assignment_status` — flat, filterable, same style choice as Module 2's `ClientPersonnelViewSet` (no nested router).

`VehicleViewSet`/`DriverViewSet` (existing, extended): new `GET /vehicles/available/` and `GET /drivers/available/` list actions — thin wrapper filtering by `is_available_for_trip()`'s underlying condition, Thosmamis's `AvailableVehiclesForTripView`-equivalent.

## 2. Trip status transition table (Phase A) — tightened vs. Thosmamis

Thosmamis's own guards, read directly from `trip_views.py`, are **not exhaustive** — e.g. `TripStartView` only explicitly rejects `IN_PROGRESS`, `CANCELLED`, and `COMPLETED`, which means (per its literal code) starting a trip that's already `DELIVERED` or `RETURNING` would technically be accepted. This reads as a real latent gap, not a deliberate design choice — nothing in the surrounding views or comments justifies it, and normal UI flow would never trigger it, but an API-level guard shouldn't rely on the frontend never sending it. Same "not everything in Thosmamis should be ported as-is" principle `README.md` already documents for Module 13. Freightbase's version below uses **exhaustive allow-lists** (only these `from` states are valid) instead of Thosmamis's deny-lists (only these `from` states are rejected) — closes the gap, documented in `memory.md` rather than silently diverging.

| Action | Valid from | Result | Precondition | Cascade |
|---|---|---|---|---|
| `start` | `planned` | `in_transit` | ≥1 `TruckAssignment` exists | `assigned` assignments → `in_transit`; their vehicle/driver → `on_trip` |
| `deliver` | `in_transit` | `delivered` | — | non-terminal assignments (not `returned`/`released`/`cancelled`) → `delivered` |
| `return` | `delivered` | `returning` | — | non-terminal assignments (not `released`/`cancelled`) → `in_transit` (return leg — Thosmamis reuses the same status value for both legs, ported as-is) |
| `complete` | `delivered` or `returning` | `completed` | — | non-cancelled assignments → `released`; vehicle/driver → `available` unless another active assignment exists elsewhere |
| `cancel` | anything except `completed`/`cancelled` | `cancelled` | — | non-terminal assignments → `cancelled`; vehicle/driver → `available` unless another active assignment exists elsewhere |

"Another active assignment exists elsewhere" check mirrors Thosmamis's signal exactly: a vehicle/driver only reverts to `available` if it has no *other* `TruckAssignment` in `assigned`/`in_transit`/`delivered` — ported because it's correct (a vehicle can, in principle, carry assignments across two trips sequentially without ever actually double-booking if the first is released before the second starts) and is exercised by a dedicated test.

## 3. Business rules / edge cases

- `Trip.trip_status` is now read-only on `TripSerializer` — the exact gap this phase exists to close ("freely PATCHable via the standard `ModelViewSet` update, no transition rules") is closed by making the field unwritable through normal CRUD entirely, not just adding actions alongside it. All status changes go through the five lifecycle actions.
- Creating a `TruckAssignment` against a vehicle/driver that's not currently `available` is rejected (`ValidationError`, 400) — a strengthening beyond what Thosmamis's create view enforces at the API layer (it relies on `AvailableVehiclesForTripView` as a UI hint, not a hard server-side rule). Chose to enforce it here since nothing in the flat file's gap list calls out double-booking as an intentional Thosmamis behavior worth preserving, and a silent double-booking bug is worse than a slightly stricter create.
- `TruckAssignment.assignment_status` is never writable directly through `TruckAssignmentViewSet.update()` — same reasoning as `BranchTransactionViewSet` (Module 1): status changes go through the lifecycle service functions only, called via the trip-level actions, never a raw `PATCH {"assignment_status": "..."}`. `TruckAssignmentSerializer` marks it read-only.
- Deleting a `TruckAssignment` outright (not just cancelling) is left as standard hard delete via `TruckAssignmentViewSet.destroy` — Thosmamis has a `pre_delete` cascade signal for this case (assignment removed entirely, not just status-changed); Freightbase's version calls the same cascade function on delete rather than a signal, for the same explicit-over-implicit reasoning as everywhere else in this pass.

## 4. Permission matrix

| Action | Permission | Rationale |
|---|---|---|
| List/retrieve Trip, TruckAssignment | `IsTenantMember` | routine operational visibility |
| Create/update/delete Trip, TruckAssignment | `IsTenantMember` | matches existing `TripViewSet`'s current gate, no change |
| `start`/`deliver`/`return`/`complete` | `IsTenantMember` | Thosmamis gates these on `CanCreateTrip`, which (per its own permission class, not re-implemented here since no transportation-specific archetype exists yet) is broader than MD/HOD-only — any coordinator can run a trip day-to-day |
| `cancel` | `IsOwnerOrHOD` | Thosmamis gates this on `IsMDorHODorTransportationManager` — closest existing Freightbase equivalent from Module 1's role layer; no separate "transportation manager" archetype exists yet, and inventing one for this single gate isn't warranted by anything else in this phase — revisit if Phase B/C introduce more transportation-specific approval gates that would justify a dedicated archetype |

## 5. Coupling point for Module 6 — see architecture.md §4

Not repeated here; `architecture.md` is the authoritative reference for the fuel-checkpoint integration point so there's exactly one place to keep it accurate when Module 6 is built.

## 6. API surface (Phase D, 2026-08-11)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/trip-payments/` | `IsTenantMember` (create/update/delete gated `can_manage_trip_financials`) | Client payments against a trip |
| POST | `/api/v1/trip-payments/{id}/confirm/` | `can_manage_trip_financials` | Rejects: cancelled or already-confirmed payment (400) |
| GET/POST | `/api/v1/trip-additional-charges/` | `IsTenantMember` (create gated `can_manage_trip_financials`) | List/create ad-hoc trip charges. Create goes through `create_trip_charge()`, not a plain serializer save — rejects: no invoice on the trip (400), charge currency mismatching the target invoice's currency (400) |
| POST | `/api/v1/trip-additional-charges/{id}/cancel/` | `can_manage_trip_financials` | Body: `{"reason": "..."}`, required. Rejects: missing reason (400), already-cancelled charge (400) |
| GET/POST | `/api/v1/contract-term-templates/` | `IsTenantMember` (create/update/delete gated `can_manage_trip_financials`) | Dashboard-editable defaults |
| GET/POST | `/api/v1/trip-contract-terms/` | `IsTenantMember` | Per-trip terms; rejects a create with neither `template` nor `contract_term` (400) |
| GET/POST | `/api/v1/destinations/` | `IsTenantMember` | Canonical destination catalog |
| GET/POST | `/api/v1/transportation-expenses/` | `IsTenantMember` | Trip-scoped `CashRequest` reporting view |
| POST | `/api/v1/transportation-expenses/{id}/resync/` | `IsTenantMember` | Re-pull amount/status snapshot from the linked cash request |

## 7. Reused patterns (Phase D)

- `create_trip_charge()`/`resolve_invoice_for_charge()` reuse `Invoice`/`InvoiceLineItem`'s existing recompute machinery (`InvoiceLineItem.save()`) rather than duplicating total-calculation logic — the mirrored line item's `save()` is what actually updates `invoice.subtotal`/`total_amount`.
- `can_manage_trip_financials` (`apps/transportation/permissions.py`) follows the same function-based, `_active_membership`-built shape as `apps.cash.permissions`/`apps.branches.permissions`/`apps.finance.permissions` — not a new pattern.

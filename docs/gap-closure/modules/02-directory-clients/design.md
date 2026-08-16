# Module 2: Directory (Clients) — Design

## 1. API surface (Phase A)

`ClientViewSet` (existing, extended): unchanged URL/action shape (`/api/v1/directory/clients/`), `ClientSerializer` gains the new fields (§2 below).

`ClientPersonnelViewSet` (new): standard `ModelViewSet` at `/api/v1/directory/client-personnel/`, filterable by `client` (query param), so a frontend can either list all personnel tenant-wide or scope to one client without a nested-router endpoint. A nested route (`/clients/{id}/personnel/`) was considered and rejected for this phase — the flat filterable list matches the existing `ClientViewSet`'s style (no nested routers used anywhere else in `apps.directory` or the sibling tenant apps) and is simpler to extend later if needed.

## 2. Serializer fields

`ClientSerializer` — add all Phase A model fields (see `architecture.md` §2) to `fields`; none are `read_only` (all are plain user-editable business data, same as the existing 7).

`ClientPersonnelSerializer` — all model fields plus `id`/`status`/`created_at`/`updated_at` as read-only, matching the existing `ClientSerializer`'s read-only convention.

## 3. Business rules / edge cases (Phase A)

- No field is required beyond what the model itself enforces (`ClientPersonnel.name`/`.phone` required, everything else optional) — this mirrors Thosmamis, which treats all of Client's new fields as genuinely optional (`blank=True, null=True` throughout).
- `ClientPersonnel.phone` uniqueness is scoped per-client (`unique_together`), not global — two different clients can share a contact's phone number (e.g. a shared logistics agent), only duplicate rows for the *same* client are rejected.
- No cross-field validation between `service_type` and which of the transportation-/clearance-specific fields are filled — Thosmamis doesn't enforce this either (its two-boolean version leaves both sets of fields fillable regardless of the booleans' state); keeping that permissive rather than adding validation Thosmamis itself doesn't have.

## 4. Permission matrix (Phase A)

| Action | Permission |
|---|---|
| List/retrieve Client, ClientPersonnel | `IsTenantMember` (any active member) |
| Create/update/delete Client, ClientPersonnel | `IsTenantMember` (any active member) |

No archetype-gated (`IsOwnerOrHOD`/`IsFinance`) write restriction on this module — client records are operational data every tenant member routinely creates/edits (unlike Branch balances or cash approvals), matching the existing `ClientViewSet`'s current permission set exactly. Re-verified this is still the right call: nothing in Thosmamis's `client_views.py` gates create/update beyond `IsAuthenticated` either (see `memory.md` re-verification entry).

## 5. Phase B design notes (not built — for when Modules 3/4/5 are ready)

Ported from Thosmamis's `apps/accounts/services/client_overview_service.py` and `apps/accounts/views/client_views.py::ClientOverviewView`, read in full during this module's re-verification pass:

- **Endpoint:** single `GET /clients/{id}/overview/` (or equivalent), gated by a new `CanViewClient360` permission — reuse Module 1's `IsOwnerOrHOD`/`IsFinance` archetype checks (`apps.core.permissions`), do not invent a parallel role check.
- **Financial summary — currency-never-summed rule (deliberate, not an oversight):** clearance billed total (`quotation_agreed + agency_fee + debt_note`, grouped by `currency`) and transportation invoiced/collected/outstanding totals (grouped by `currency`), returned as `{'clearance': {<currency>: {...}}, 'transportation': {<currency>: {...}}}`. Never collapse this into a single cross-currency number — Thosmamis's own `get_combined_revenue()` does that and its docstring explicitly says to prefer the currency-broken-out version instead. Port that same discipline.
- **Sub-lists, each independently paginated:** clearance files (with a status-count breakdown header), transportation trips, invoices split into outstanding (`SENT`/`PARTIALLY_PAID`/`OVERDUE`) vs. paid-or-cancelled, and bond files (via `Q(client=client) | Q(clearance_file__client=client)` — a bond file reaches a client either directly or through its linked clearance file) with stats (total/closed/pending counts, chassis totals).
- **Genuinely blocked today**, confirmed 2026-08-10: `apps.finance` (invoices) doesn't exist in Freightbase at all; Module 3 (clearance files) and Module 4 (transportation trips) are both too thin to aggregate meaningfully. Do not attempt a partial version of this endpoint — a Client 360 view missing 3 of its 4 sections is misleading, not useful.

## 6. API surface (Phase B, 2026-08-11 — built)

`GET /api/v1/directory/clients/{id}/overview/` (`ClientOverviewView`, plain `APIView`, not router-registered since it's not a CRUD resource) — `CanViewClient360` (`IsOwnerOrHOD` OR `IsFinance`). Query params: `files_page`/`files_page_size`, `trips_page`/`trips_page_size`, `outstanding_invoices_page`/`_page_size`, `paid_invoices_page`/`_page_size`, `bond_files_page`/`_page_size` (each independently paginated via a small local `_paginate()` helper wrapping `django.core.paginator.Paginator` — no DRF pagination class involved, since DRF's pagination is one-per-view by design and this view has five independent lists).

## 7. Phase B — built as designed, differences noted in `rules.md`

`design.md` §5's design notes (written 2026-08-10, before Modules 3/4/5 existed) held up almost exactly — the currency-never-summed rule, the four-section shape (financial summary, files, trips, invoices split outstanding/paid, bond files), and the permission gate all match what was actually built. The differences that did surface (bond-file client linkage, chassis stat field names, clearance status-breakdown field) are real adaptations to Freightbase's actual field names, not design mistakes — see `rules.md`'s "Phase B built" section for the specifics.

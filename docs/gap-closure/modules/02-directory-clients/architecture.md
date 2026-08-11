# Module 2: Directory (Clients) — Architecture

## 1. System context

`apps.directory` is a `TENANT_APPS` app (confirmed in `freightbase/settings/base.py:46`) — `Client` and `ClientPersonnel` rows live in each tenant's private schema, isolated the same way `Branch`/`Department`/`CashRequest` are. No cross-schema FK concerns here: both models are entirely tenant-scoped, and `ClientPersonnel.client` is a same-schema FK to `Client`. This is simpler than Module 1's `BranchAuthorization`/`DepartmentAssignment` pattern — there's no shared-schema model in this module's design at all.

## 2. Data model

### `Client` (extended, Phase A)
Existing fields (unchanged): `name`, `email`, `phone`, `tin_number`, `service_type` (choice: clearance/transport/both), `city`, `country`, plus `StatusModel`'s `status`/`status_changed_at`/`status_changed_by`/`deleted_at`.

New fields (Phase A):
| Field | Type | Notes |
|---|---|---|
| `company_registration_number` | CharField(50), blank | |
| `import_license_number` | CharField(100), blank | Clearance-specific |
| `preferred_bonded_warehouse` | CharField(100), blank | Clearance-specific |
| `preferred_payment_terms` | CharField(50), blank | Transportation-specific, e.g. "30 days", "COD" |
| `preferred_cargo_types` | TextField, blank | Transportation-specific, free text |
| `logistics_contact_name` | CharField(255), blank | Transportation-specific |
| `logistics_contact_phone` | CharField(20), blank | |
| `logistics_contact_email` | EmailField, blank | |
| `physical_address` | TextField, blank | |
| `postal_address` | CharField(200), blank | |
| `notes` | TextField, blank | |

Deliberately **not** ported: Thosmamis's `clearance_client`/`transportation_client` booleans (kept Freightbase's existing `service_type` single choice — see `prd.md` §2), `alternative_phone` (Freightbase has no equivalent need identified, can be added later if a real gap surfaces).

Indexes added: `name` (search field already, but not indexed), `service_type` (already a filter field). Matches Thosmamis's index list adjusted for the single-field `service_type` instead of two booleans.

### `ClientPersonnel` (new, Phase A)
| Field | Type | Notes |
|---|---|---|
| `client` | FK → `directory.Client`, `related_name="personnel"`, CASCADE | |
| `name` | CharField(255) | required |
| `title` | CharField(100), blank | e.g. "Logistics Manager" |
| `phone` | CharField(20) | required |
| `email` | EmailField, blank | |
| `department` | CharField(100), blank | |
| `contact_for_clearance` | BooleanField, default False | |
| `contact_for_transportation` | BooleanField, default False | |
| `contact_for_payment` | BooleanField, default False | |
| `is_primary_contact` | BooleanField, default False | |
| `notes` | TextField, blank | |

Ported as-is from Thosmamis's `ClientPersonnel`, minus its separate `is_active` field — Freightbase's `StatusModel` (which `ClientPersonnel` also extends) already provides `status`/soft-delete, so a second boolean would be redundant. `unique_together = ("client", "phone")` kept (prevents duplicate phone numbers per client). Indexes: `(client, status)`, `contact_for_clearance`, `contact_for_transportation`, `is_primary_contact`.

### Phase B (built, 2026-08-11)
No new models — `apps/directory/services/client_overview_service.py` is pure aggregation functions (no persisted state) reading from `Client`'s reverse relations into Modules 3/4/5/7's models: `client.clearance_files` (Module 3), `client.trips` (Module 4), `client.invoices` (Module 5), `client.bond_files` (Module 7). All four related names confirmed directly against each model's live field definitions, not assumed from the design doc alone.

## 3. Data-flow maps (RULES.md §4 template)

### Client create/update (Phase A)
- **Source:** `POST/PATCH /api/v1/directory/clients/{id}/` via `ClientViewSet`
- **Used by:** any later module referencing a client by FK (Operations' `ClearanceFile.client`, Fleet's `TransportationTrip.client`, once those exist)
- **Altered by:** `ClientViewSet.create`/`update`/`partial_update` (standard `ModelViewSet` behavior, `IsTenantMember` write-gated same as read — no stricter permission needed, this is a low-risk record type unlike Branch/CashRequest)
- **Final destination:** `directory_client` table, tenant schema
- **Tenant isolation check:** `TenantScopedMixin` + tenant-scoped Postgres schema — structural, not filter-based; confirmed by test (two tenants creating a client with the same `name`/`tin_number` don't collide)

### ClientPersonnel create/update/delete (Phase A)
- **Source:** `POST/PATCH/DELETE /api/v1/directory/client-personnel/` via `ClientPersonnelViewSet`
- **Used by:** `ClientDetailSerializer`-equivalent nested `personnel` list (not built this phase — Freightbase's `ClientSerializer` stays flat; a nested read can be added when a consumer needs it, no premature endpoint)
- **Altered by:** `ClientPersonnelViewSet` — write-gated `IsTenantMember` (same rationale as `Client` above); soft-delete via `TenantScopedMixin.perform_destroy`
- **Final destination:** `directory_clientpersonnel` table, tenant schema
- **Tenant isolation check:** FK to tenant-scoped `Client` + tenant schema — same structural guarantee; confirmed by test mirroring `test_department_assignment_is_isolated_across_tenants`

### Client 360 (Phase B, built)
- **Source:** `GET /api/v1/directory/clients/{id}/overview/` via `ClientOverviewView`
- **Used by:** nothing downstream yet — a terminal read view
- **Altered by:** nothing — read-only aggregation across `clearance_files`, `trips`, `invoices`, `bond_files`, no writes
- **Final destination:** response body only, not persisted
- **Tenant isolation check:** every underlying queryset is tenant-scoped like every other endpoint in this program; `Client.internal.get(pk=pk)` itself only ever resolves within the requesting tenant's own schema — confirmed by test

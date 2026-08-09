# Module 2: Directory (Clients)

**Status:** 🟡 Partial
**Owner:** _unassigned_
**Thosmamis reference:** `apps/accounts/{models/client.py, views/client_views.py, serializers/client_*.py, services/client_overview_service.py}`
**Freightbase location:** `apps/directory/{models/client.py, views/clients.py, serializers/client.py}`
**Verification:** models + views + serializers + service layer read directly in both repos

## Current state in Freightbase

`Client` exists with 7 fields (name, email, phone, tin_number, service_type, city, country) behind a single `ClientViewSet` (standard `ModelViewSet`: list/create/retrieve/update/delete, search on name/email/phone/tin/city, filter by service_type, tenant-scoped via `TenantScopedMixin` + `IsTenantMember`). It's a working, clean record — just thin, and missing one entire feature, not just fields.

**The bigger gap found by reading the view code, not just the model:** Thosmamis has a Client 360 endpoint (`ClientOverviewView` + `apps/accounts/services/client_overview_service.py`) that Freightbase has no equivalent of anywhere. It's a single aggregation view returning, for one client: paginated clearance files (with a status-count breakdown), paginated transportation trips, paginated invoices split into outstanding vs. paid/cancelled, paginated bond files (with stats), and a financial summary broken out **by currency** (explicitly never summed across currencies — clearance billing total vs. transportation invoiced/collected/outstanding, each per currency). It's gated by a dedicated `CanViewClient360` permission (MD/Finance/HOD/superuser only). This is real, deliberately-built cross-module business intelligence, not boilerplate CRUD — it's the kind of feature a client-facing account manager would use daily, and porting the fields above without this endpoint would leave a real capability gap even once the `Client` model itself reaches parity.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Service-type detail | Two independent booleans (`clearance_client`, `transportation_client`) so a client can be both, with service-specific method logic | Single `service_type` choice field (clearance/transport/both) — functionally similar but less flexible if a client's services change over time | P2 (current approach is acceptable, revisit if it causes friction) |
| Business identity fields | `company_registration_number`, `import_license_number`, `preferred_bonded_warehouse` | Only `tin_number` | P1 |
| Transportation-specific contact fields | `preferred_payment_terms`, `preferred_cargo_types`, `logistics_contact_name/phone/email` | None | P1 (blocks Fleet/Operations trip-client workflows matching Thosmamis) |
| Clearance-specific fields | `import_license_number`, `preferred_bonded_warehouse` | None | P1 (blocks Bond/Operations matching Thosmamis) |
| Address detail | `physical_address`, `postal_address`, `city`, `country` | Only `city`, `country` | P2 |
| Client personnel / contacts | `ClientPersonnel` model (named contacts per client) | None | P1 |
| Notes field | Free-text notes | None | P2 |
| Indexing | Indexes on `client_name`, service-type booleans | Unknown — verify | P2 |
| **Client 360 / overview endpoint** | `ClientOverviewView`: aggregated files/trips/invoices/bond-files (paginated per sub-list) + currency-broken-out financial summary, gated by `CanViewClient360` | **Nothing** — no aggregation endpoint of any kind | P0 — real, distinct feature, not a field gap; needs its own permission class and depends on Modules 3 (Operations), 4 (Fleet/trips), 5 (Finance/invoices), and 7 (Bond) existing first |
| Soft delete | `mark_deleted()` on destroy | Confirm `Client.internal` manager (referenced in `ClientViewSet.get_queryset`) implements equivalent soft-delete/visibility filtering — likely already handled, verify | P2 |

## Tenant-configuration decisions

- [ ] None of this needs to be tenant-configurable — client fields are structural, not business-rule-driven. This module is a straightforward port, not a design decision module.
- [ ] Confirm whether `service_type` as a single choice vs. Thosmamis's two independent booleans should change — recommend keeping Freightbase's current approach (simpler) unless a real tenant hits the limitation.

## Implementation checklist

**Phase A — Model depth**
- [ ] Extend `Client` model: `company_registration_number`, `import_license_number`, `preferred_bonded_warehouse`, `preferred_payment_terms`, `preferred_cargo_types`, `logistics_contact_name`, `logistics_contact_phone`, `logistics_contact_email`, `physical_address`, `postal_address`, `notes`
- [ ] Add `ClientPersonnel` model (client FK, name, role/title, phone, email, is_primary)
- [ ] Migration
- [ ] Update `ClientSerializer` to expose new fields; add `ClientPersonnelSerializer` + nested or separate endpoint
- [ ] Add appropriate `db_index` on frequently-filtered fields (client name search, service type)
- [ ] Tests: client CRUD with new fields, client-personnel CRUD, cross-tenant isolation for clients

**Phase B — Client 360 endpoint (sequence this after Modules 3, 4, 5, 7 have enough depth to aggregate from)**
- [ ] `CanViewClient360`-equivalent permission class (reuse the role-archetype layer from Module 1 Phase A once it exists)
- [ ] `client_overview_service.py`-equivalent: financial-summary-by-currency functions (clearance billed total, transportation invoiced/collected/outstanding), clearance-status breakdown, bond-files queryset + stats — port the currency-never-summed rule explicitly, it's a deliberate correctness choice in the original, not an oversight
- [ ] `ClientOverviewView`: paginated files/trips/invoices(outstanding vs. paid)/bond-files sub-lists + financial summary
- [ ] Tests: financial summary correctness against fixture data with mixed currencies, pagination of each sub-list independently, permission gating

## Acceptance criteria
- [ ] A client record captures everything a Thosmamis clearance or transport file references today (no missing field forces a workaround elsewhere)
- [ ] Client personnel can be added/edited/removed against a client
- [ ] A client's 360 view returns correct, currency-separated financial totals and correctly paginated sub-lists, matching Thosmamis's output on a parallel test case

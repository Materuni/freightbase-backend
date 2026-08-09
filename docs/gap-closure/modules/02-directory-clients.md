# Module 2: Directory (Clients)

**Status:** 🟡 Partial
**Owner:** _unassigned_
**Thosmamis reference:** `apps/accounts/models/client.py` (`Client`, `ClientPersonnel`)
**Freightbase location:** `apps/directory/models/client.py`

## Current state in Freightbase

`Client` exists with 7 fields (name, email, phone, tin_number, service_type, city, country) and basic serializer/views. It's a working record, just thin — 81 total lines in the app versus Thosmamis's single `Client` model alone running ~330 lines plus a separate `ClientPersonnel` model.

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

## Tenant-configuration decisions

- [ ] None of this needs to be tenant-configurable — client fields are structural, not business-rule-driven. This module is a straightforward port, not a design decision module.
- [ ] Confirm whether `service_type` as a single choice vs. Thosmamis's two independent booleans should change — recommend keeping Freightbase's current approach (simpler) unless a real tenant hits the limitation.

## Implementation checklist

- [ ] Extend `Client` model: `company_registration_number`, `import_license_number`, `preferred_bonded_warehouse`, `preferred_payment_terms`, `preferred_cargo_types`, `logistics_contact_name`, `logistics_contact_phone`, `logistics_contact_email`, `physical_address`, `postal_address`, `notes`
- [ ] Add `ClientPersonnel` model (client FK, name, role/title, phone, email, is_primary)
- [ ] Migration
- [ ] Update `ClientSerializer` to expose new fields; add `ClientPersonnelSerializer` + nested or separate endpoint
- [ ] Add appropriate `db_index` on frequently-filtered fields (client name search, service type)
- [ ] Tests: client CRUD with new fields, client-personnel CRUD, cross-tenant isolation for clients

## Acceptance criteria
- [ ] A client record captures everything a Thosmamis clearance or transport file references today (no missing field forces a workaround elsewhere)
- [ ] Client personnel can be added/edited/removed against a client

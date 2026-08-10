# Module 2: Directory (Clients) — Phases

This is the authoritative, checkbox-driven implementation tracker for this module. See `../../RULES.md` §3 for what "done" requires for each phase before moving to the next.

## Verification checklist (completed before Phase A — see RULES.md §1)

- [x] Re-verification pass 2026-08-10: `git log` checked for `apps/directory` (Freightbase) and the Thosmamis client files — no drift since the flat file's 2026-08-09 audit.
- [x] Read live code directly (not the doc's characterization): Freightbase's `Client` model, `ClientViewSet`, `ClientSerializer`, `urls.py`, `admin.py` — all confirmed to match the flat file exactly (7 fields, standard `ModelViewSet`, `IsTenantMember`).
- [x] Read Thosmamis's `Client`, `ClientPersonnel`, `client_views.py`, `client_serializers.py`, `client_overview_serializers.py`, `client_overview_service.py` in full — confirmed exact field types/constraints for Phase A and the exact aggregation shape for Phase B (see `architecture.md`/`design.md`).
- [x] Confirmed Phase B's blocking dependency is still genuinely unmet: `README.md` tracker as of 2026-08-10 — Module 3 🟡 Partial, Module 4 🟡 Partial/thin, Module 5 🔴 not started at all (`apps.finance` doesn't exist), Module 7 🟢 near-complete. 3 of 4 aggregation sources missing or thin.
- [x] Logged in `memory.md`

## Phase A — Model depth
**Status:** complete (2026-08-10)
**Depends on:** nothing (Client/ClientPersonnel are self-contained, no cross-module FK)

- [x] Extend `Client` model: `company_registration_number`, `import_license_number`, `preferred_bonded_warehouse`, `preferred_payment_terms`, `preferred_cargo_types`, `logistics_contact_name`, `logistics_contact_phone`, `logistics_contact_email`, `physical_address`, `postal_address`, `notes` — see `architecture.md` §2 for exact types
- [x] Add `ClientPersonnel` model (client FK, name, title, phone, email, department, contact_for_clearance/transportation/payment, is_primary_contact, notes) — `unique_together = ("client", "phone")`, indexes per `architecture.md` §2 — `apps/directory/models/personnel.py`
- [x] Migration (`apps/directory/migrations/0002_client_company_registration_number_and_more.py`) + admin registration
- [x] Updated `ClientSerializer` to expose new fields; added `ClientPersonnelSerializer` + `ClientPersonnelViewSet` (flat, filterable by `client` — see `design.md` §1 for why not nested) — registered at `/api/v1/directory/client-personnel/`
- [x] `db_index` on `Client.name` and `Client.service_type`
- [x] Tests: Client CRUD with new fields, ClientPersonnel CRUD (incl. unique-phone-per-client 400), cross-tenant isolation for both — `apps/directory/tests/test_client.py`, 8 tests, full suite 131/131 passing
- [x] Data flow documented in `architecture.md` §3 — confirmed accurate against the built implementation

## Phase B — Client 360 endpoint (blocked — see prd.md §2, design.md §5)
**Status:** not started, genuinely blocked
**Depends on:** Module 3 (Operations/Clearance), Module 4 (Fleet/Transportation), Module 5 (Finance/Payroll) reaching sufficient depth to aggregate from; Module 7 (Bond) already ready

- [ ] `CanViewClient360` permission class (reuse Module 1's `IsOwnerOrHOD`/`IsFinance` archetype layer — do not build a parallel role check)
- [ ] `client_overview_service.py`-equivalent: currency-broken-out financial summary (clearance billed total, transportation invoiced/collected/outstanding), clearance-status breakdown, bond-files queryset + stats — port the currency-never-summed rule explicitly (see `design.md` §5)
- [ ] `ClientOverviewView`: paginated files/trips/invoices(outstanding vs. paid)/bond-files sub-lists + financial summary
- [ ] Tests: financial summary correctness against fixture data with mixed currencies, pagination of each sub-list independently, permission gating

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3. Phase B's items stay unchecked and the module's status stays compound ("Phase A complete, Phase B blocked") until its dependencies clear — do not round up to "complete" while Phase B is outstanding.

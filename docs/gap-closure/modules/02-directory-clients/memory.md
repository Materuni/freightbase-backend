# Module 2: Directory (Clients) — Memory

## 2026-08-10 — Scaffold + re-verification pass, Phase A started

Scaffolded from the flat file (`docs/gap-closure/modules/02-directory-clients.md`, left in place) into this six-file structure, per the master build order (position 9, `gap-closure-module-workflow` skill) — this is the module directly after Module 1 Phase D, which completed and was committed earlier the same session.

**Re-verification findings (RULES.md §1):**
- Freightbase's live `Client`/`ClientViewSet`/`ClientSerializer` match the flat file's characterization exactly — no drift. `apps.directory` confirmed as a `TENANT_APPS` app (`freightbase/settings/base.py:46`).
- Read Thosmamis's `Client`/`ClientPersonnel` models and the full Client 360 stack (`client_views.py`, `client_serializers.py`, `client_overview_serializers.py`, `client_overview_service.py`) directly — the flat file's Phase B description was accurate; captured the exact query shape (currency-grouped aggregates via `Coalesce(Sum(...), Value(Decimal('0.00')))`, the `Q(client=client) | Q(clearance_file__client=client)` bond-file reach pattern) in `design.md` §5 for whenever Phase B is picked up.
- Confirmed Phase B's blocking dependency is still genuinely unmet via `README.md`'s tracker: Module 5 (Finance/Payroll, source of `Invoice`) is 🔴 **not started at all** — `apps.finance` doesn't exist in Freightbase yet, not even thin. Modules 3 and 4 are both partial/thin. Only Module 7 (Bond) is ready. This is a harder block than "needs more depth" — one full data source is entirely absent. No attempt made at Phase B this session; scoped to Phase A only, per the flat file's own sequencing note and confirmed correct by this pass.

**Design decision re-confirmed, not re-litigated:** kept Freightbase's single `service_type` choice field rather than porting Thosmamis's two independent booleans (`clearance_client`/`transportation_client`). The flat file already recommended this; this pass found no new reason to reverse it — no current requirement needs a client to independently toggle two services with a logged transition history the way Thosmamis's `add_transportation_service()`/`remove_clearance_service()` do.

**`ClientPersonnel` field simplification:** Thosmamis's `ClientPersonnel` has both `is_active` (plain boolean) and inherits status tracking separately; Freightbase's version extends `StatusModel` (which every tenant-scoped model here already does), so a redundant `is_active` boolean was dropped in favor of the existing `status` field's `active`/`suspended`/`archived`/`deleted` states. Everything else ported field-for-field.

## 2026-08-10 — Phase A complete

Implemented as designed in `architecture.md`/`design.md`, no deviations found during the build:
- `Client` extended with all 11 new fields; `apps/directory/models/personnel.py` adds `ClientPersonnel` (new file, following the existing one-model-per-file convention already used by `apps.branches`).
- `ClientPersonnelSerializer` relies on DRF's auto-generated `UniqueTogetherValidator` for the `(client, phone)` constraint rather than a manual `validate()` — confirmed working via a dedicated test (`test_client_personnel_unique_phone_per_client`, expects 400) rather than assuming it.
- `ClientPersonnelViewSet` registered flat (not nested) at `/api/v1/directory/client-personnel/`, filterable by `client` — matches `design.md` §1's reasoning.
- Migration `0002_client_company_registration_number_and_more` applied clean; no data migration needed (all new fields are `blank=True`/nullable-equivalent, existing rows unaffected).
- Tests: 8 new (`apps/directory/tests/test_client.py`) covering Client CRUD with new fields, soft-delete, cross-tenant isolation, ClientPersonnel CRUD + unique-phone validation + soft-delete + cross-tenant isolation. Full suite: 131/131 passing (123 prior + 8 new).
- `README.md` tracker and this module's `prd.md`/`phases.md` updated to reflect Phase A complete, Phase B still blocked (unchanged assessment from the scaffold pass earlier the same day).

Per the master build order (`gap-closure-module-workflow` skill), next up is Module 4 (Fleet/Transportation) — scaffold + implement — since Module 2 Phase B stays blocked and Module 1 Phase E is explicitly deferred until Module 2 has an owner decision on Client 360 (still pending, unaffected by this phase).

## 2026-08-11 — Module 5 Phase A landed (Client 360 still blocked, but on fewer sources)

Module 5 (Finance/Payroll) Phase A shipped `Salary` and real `Invoice`/`InvoiceLineItem`/`Payment` depth — the "not started at all" state noted 2026-08-10 is stale as of this date. Client 360 (Phase B) is not unblocked yet: it still needs Modules 3 and 4 at sufficient depth too (both remain 🟡 Partial per `README.md`), and it needs `Invoice` queryable by client with real aggregates, which Module 5 Phase A does support (`Invoice.client` FK, `subtotal`/`total_amount`/`paid_amount`/`outstanding_amount` all real and correctly maintained). Re-check `README.md`'s tracker again before starting Phase B rather than trusting this note by itself — it will go stale the same way the 2026-08-10 entry did.

## 2026-08-11 — Phase B: Client 360 endpoint built

**Who/what:** same agent session that just finished Module 5 (Finance/Payroll) and Module 4 Phase D — Phase B's blocking dependency (Modules 3, 4, 5 reaching depth) cleared as a direct consequence. Picked up per the master build order re-verification step, ahead of Module 1 Phase E (which itself depends on this phase).

**What was checked:** Re-read Thosmamis's `client_overview_service.py`/`ClientOverviewView` fresh. Read Freightbase's actual `ClearanceFile`, `Trip`, `Invoice`, `InBondFile` model definitions directly (all built in this same broader session, after the 2026-08-10 design notes were written) rather than trusting the design doc's assumptions about their shape.

**What was found:** Two real field/relationship differences from the design doc (bond-file client linkage is a single required FK in Freightbase vs. Thosmamis's OR-of-two-paths; bond chassis stat field names differ) and one deliberate naming choice (clearance status breakdown grouped by `file_status`, Freightbase's business-workflow field, not the generic `status` soft-delete field) — see `rules.md` for the full account. Everything else in the 2026-08-10 design notes held up exactly as written.

**Decisions made:** Reused each source app's existing full serializer for the overview's sub-lists instead of building four bespoke lightweight ones (see `rules.md`). Built `_paginate()` as a small local helper rather than reusing a DRF pagination class, since this view has five independent sub-lists needing separately-namespaced page params, which DRF's one-pagination-per-view design doesn't support directly.

**Next steps:** Module 2 is now feature-complete for its documented scope (Phases A and B both done). Per the master build order, Module 1 Phase E (leave requests + client-overview-ownership decision, now unblocked) is next, unless a later module is prioritized again.

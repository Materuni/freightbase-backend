# Module 3: Operations (Clearance) — Phases

This is the authoritative, checkbox-driven implementation tracker for this module. See `../../RULES.md` §3 for what "done" requires for each phase before moving to the next.

## Verification checklist (completed before Phase A — see RULES.md §1)

- [x] Re-verification pass 2026-08-10: `git log` checked for `apps/operations` (Freightbase) — no drift since the flat file's audit; the stage-engine and `assign`/`advance`/`start_workflow` actions match the flat file's characterization exactly, including the confirmed absence of any role/ownership gate.
- [x] Read Thosmamis's `apps/clearance/services/clearance_status_service.py` and `transfer_service.py` in full — confirmed the exact rule (`ClearanceStatusService.update_status`: Declaration-HOD-before-first-transfer / current-holder-after) and the much richer department-transfer machinery surrounding it (accept/reject transfers, submit-to-HOD, notification payloads) that Phase A deliberately does not port — see `rules.md`.
- [x] Confirmed Freightbase's `apps.departments.Department.CATEGORY_CHOICES` already includes `"declaration"` — built with exactly this use case in mind, no new category needed.
- [x] Logged in `memory.md`

## Phase A — Status-update authorization (the P0 gap)
**Status:** complete (2026-08-10)
**Depends on:** Module 1 Phase A (role layer) and Phase D (Department/DepartmentAssignment) — both complete

- [x] `apps/operations/permissions.py::CanActOnClearanceFile` — Declaration-HOD-before-assignment / current-holder-after rule, translated to Freightbase's `assigned_to` model (no separate transfer-history model built — decision in `rules.md`)
- [x] Wired into `start_workflow`/`advance`/`assign` via `ClearanceFileViewSet.get_permissions()`; plain CRUD unchanged
- [x] Tests: non-holder denied on `advance`/`assign`, Declaration HOD can act pre-assignment, non-Declaration-HOD member (including a differently-departmented HOD) cannot act pre-assignment, a HOD with no department assignment denied, ownership transfer correctly re-gates the next action (old holder loses access, new holder gains it), owner break-glass bypass, a plain HOD does NOT get the break-glass bypass (confirms the bypass is narrower than `IsOwnerOrHOD`), cross-tenant HOD-scoping isolation — `apps/operations/tests/test_clearance_authorization.py`, 11 tests, full suite 160/160 passing
- [x] Data flow documented in `architecture.md` §3 — confirmed accurate against the built implementation

## Phase B — File model depth (not started)
**Status:** not started
**Depends on:** nothing new — independent of Phase A

- [ ] Reference fields (`file_reference_pad`, `file_reference_tansad`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis`)
- [ ] Financial fields (`quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate`)
- [ ] Per-tenant, per-year sequential file numbering, concurrency-safe (`select_for_update`-based, port the `_next_file_number` pattern)
- [ ] `update_declaration_references` action + permission
- [ ] Migration + tests

## Phase C — File type catalog (not started)
**Status:** not started
**Depends on:** nothing new

- [ ] `ClearanceFileType` model (tenant-scoped, FK to default `ClearanceWorkflowType`), replacing the fixed `file_type` choices field
- [ ] `ClearanceSubFileType` if confirmed as a real day-to-day need, not a Thosmamis-specific artifact
- [ ] Data migration path for existing `file_type` values → new catalog rows
- [ ] Decide and implement the routing-flags-vs-stage-engine question (flat file recommends: the stage engine fully replaces the need for `skip_operations_stage`/`direct_to_finance_from_declaration` — define multiple `ClearanceWorkflowType`s instead; still needs an explicit decision recorded once this phase starts)

## Phase D — Supporting workflows (not started)
**Status:** not started
**Depends on:** Phase B (financial/reference fields referenced by creation documents)

- [ ] `ClearanceFileCreationDocument` model + endpoint
- [ ] `submit` action, if confirmed as a real workflow requirement and not a UI-only artifact
- [ ] Tests: file numbering under concurrent creation, stage transitions respecting `sla_hours`, cross-tenant isolation for clearance files and workflow types

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

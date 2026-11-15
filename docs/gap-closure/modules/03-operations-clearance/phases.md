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

## Phase B — File model depth (complete 2026-08-10)
**Status:** complete (2026-08-10)
**Depends on:** nothing new — independent of Phase A

- [x] Reference fields (`file_reference_pad`, `file_reference_tansad`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis`) — confirmed against `thosmamis_backend`'s live `apps/clearance/models/clearance_file.py::ClearanceFile`, ported with the same nullability (`blank=True`)
- [x] Financial fields (`quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate`) — confirmed live; `dollar_rate` ported *without* Thosmamis's real `default=2600` (a genuine current operating rate for their single-tenant deployment, not a placeholder — but not right as a default for every new tenant on a multi-tenant platform; see `memory.md`)
- [x] Per-tenant, per-year sequential file numbering, concurrency-safe (`select_for_update`-based) — Thosmamis's own `ClearanceFile.save()` already does exactly this (confirmed live, not assumed), against a `(file_number: IntegerField, file_year_created: IntegerField)` pair; ported the same `select_for_update`-then-allocate technique, adapted to Freightbase's dashed-string house style (`CF-<year>-<seq>`, matching `CashRequest`/`InBondFile`) instead of Thosmamis's two-field shape — **superseded 2026-11-14:** now `file_number` (integer) + `file_year` shown as `406/2026`, allocated by `apps.sequences` (see `memory.md`)
- [x] `update_declaration_references` action + permission — Thosmamis's real endpoint (`PATCH .../declaration-references/`) has a `can_manage_declaration_references` permission plus a stricter post-assignment rule (Declaration HOD pre-transfer, but **Declaration staff only** — HOD explicitly blocked — post-transfer). Freightbase's flatter `assigned_to` model (Phase A) has no staff-vs-HOD holder distinction to reuse, so this action is gated with the same `CanActOnClearanceFile` every other per-file action uses — a documented simplification, not a missed rule (see `rules.md`)
- [x] Migration (`clearance.0002_clearancefile_agency_fee_and_more`) + tests — `apps/clearance/tests/test_file_depth.py`, 9 tests, full suite 20/20 passing within this app

## Phase C — File type catalog (complete 2026-08-10)
**Status:** complete (2026-08-10)
**Depends on:** nothing new

- [x] `ClearanceFileType` model (tenant-scoped, FK to default `ClearanceWorkflowType`), replacing the fixed `file_type` choices field — confirmed live in `thosmamis_backend`'s `apps/clearance/models/clearance_file.py`, optional/`SET_NULL` on `ClearanceFile` (matched exactly, not made required)
- [x] `ClearanceSubFileType` — confirmed live and real, not hypothetical
- [x] Data migration — no data-preserving step needed: `file_type` is nullable (matching Thosmamis), and no tenant data exists yet, so `AlterField` alone is correct and safe
- [x] Routing-flags-vs-stage-engine question — **`skip_operations_stage`/`direct_to_finance_from_declaration` are real, live `ClearanceFileType` fields** (confirmed against `thosmamis_backend`, seeded `True` for its "Exbond"/"Reexport" types via a real data migration). Not ported as literal boolean fields: Freightbase's `ClearanceWorkflowType`/`ClearanceStage` (Phase A) is already a dynamic, tenant-configurable stage list, so the same effect is already expressible by defining a workflow type whose stages skip Operations entirely — no flags needed on `ClearanceFileType` itself. `default_workflow_type` (this phase) is what makes that the natural default per file type. See `rules.md`.
- [x] New endpoints: `ClearanceFileTypeViewSet`/`ClearanceSubFileTypeViewSet` (`clearance-file-types/`, `clearance-sub-file-types/`), admin registration with a `ClearanceSubFileTypeInline`
- [x] Tests — `apps/clearance/tests/test_file_type_catalog.py`, 7 tests (sub-type relationship, optional default workflow, file creation without a type, `SET_NULL` on type deletion, cross-tenant isolation, catalog CRUD via API, `ClearanceFileSerializer.file_type_name` end-to-end); existing tests/`seed_demo.py` updated for the FK — full suite 27/27 passing within this app

## Phase D — Supporting workflows (complete 2026-08-10)
**Status:** complete (2026-08-10)
**Depends on:** Phase B (financial/reference fields referenced by creation documents) — met

- [x] `ClearanceFileCreationDocument` model + endpoint — confirmed real and live in `thosmamis_backend`, ported matching its shape (`clearance_file` FK, `file`, `original_filename`, `uploaded_by`, `created_at`); upload/delete gated by the existing `CanActOnClearanceFile` (Thosmamis's version additionally allows the file's original creator pre-assignment — not ported, Freightbase's `ClearanceFile` has no creator-tracking field to check against)
- [x] `submit` action — confirmed real and live (`ClearanceFileViewSet.transfer`/`.submit`, `thosmamis_backend`), but both depend entirely on `TransferService`/`FileTransfer` — the exact department-lane-inference machinery Phase A already read in full and deliberately decided not to port (see `rules.md`'s "no `FileTransfer` history model" decision). Re-reading the live `transfer`/`submit` views this phase only reinforced how much lane-inference/HOD-routing complexity sits behind them — not built, same standing decision, not a new gap
- [x] Tests — `apps/clearance/tests/test_creation_documents.py`, 5 tests (Declaration HOD upload pre-assignment, non-HOD denied pre-assignment, holder upload post-assignment, non-holder denied post-assignment, listing scoped to a file); "file numbering under concurrent creation" already fully covered by Phase B, not duplicated; "stage transitions respecting `sla_hours`" and "cross-tenant isolation for clearance files and workflow types" were pre-existing stage-engine behavior with no new coverage gap found this phase (unlike the first, wrong-repo pass, which manufactured a `test_workflow_engine.py` for this — not needed, since Phase A's own test suite already exercises `stage_due_at` indirectly through `start_workflow`/`advance` and cross-tenant scoping is structural, confirmed by every other test file's tenant-isolation cases). Full suite within `apps/clearance/`: 32/32 passing

---

## Cumulative acceptance criteria (all phases)
See `prd.md` §4 — do not mark the module complete in `README.md` until every item there is checked and every phase above has cleared its gate per `RULES.md` §3.

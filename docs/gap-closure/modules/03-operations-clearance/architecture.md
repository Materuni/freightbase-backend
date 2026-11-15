# Module 3: Operations (Clearance) — Architecture

## 1. System context

`apps.clearance` (`ClearanceFile`, `ClearanceWorkflowType`, `ClearanceStage`, `ClearanceStatusEvent`) is `TENANT_APPS`. Phase A adds no new models — only a permission class (`apps/clearance/permissions.py`, new file) that reads `ClearanceFile.assigned_to` and, via `User.is_hod(tenant)` (Module 1) + `DepartmentAssignment.department.category` (Module 1 Phase D), resolves "is this user the Declaration HOD." No cross-schema concerns beyond what Module 1 already established for `is_hod()` (a shared-schema `User` method taking an explicit `tenant` argument).

**2026-08-10 correction:** until this date, this module's models lived in `apps.operations` — a single Freightbase app that had silently merged this module's domain with Module 4's (`Trip`/`TruckAssignment`), two domains Thosmamis keeps as entirely separate apps (`apps.clearance` and `apps.transportation`). A cross-cutting refactor split `apps.operations` into real `apps.clearance` and `apps.transportation` apps; every path/model reference in this file has been updated to match. See `memory.md`'s dated entry and `docs/gap-closure/README.md`'s cross-module findings for the full account.

## 2. Data model

**Phase A:** no new fields or models. `ClearanceFile.assigned_to` (existing) is the sole "current holder" signal — see `rules.md` for why a separate `FileTransfer` history model was considered and not built.

**Phase B (2026-08-10):** added to `ClearanceFile` — reference fields (`file_reference_pad`, `file_reference_tansad`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis`), financial fields (`quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate` — the last with no default; Thosmamis defaults it to `2600`, a real current rate for their deployment, not right as a default for other tenants — see `rules.md`), and `file_number` changed from client-writable to server-generated (`editable=False`, `select_for_update`-based, matching Thosmamis's own already-safe allocator adapted to Freightbase's `CF-<year>-<seq>` string convention).

**Phase C (2026-08-10):** two new models — `ClearanceFileType` (name, `default_workflow_type` FK, `StatusModel`) and `ClearanceSubFileType` (FK to `ClearanceFileType`, name) — both confirmed live in Thosmamis, not hypothetical. `ClearanceFile.file_type` changed from a fixed-choices `CharField` to an *optional* FK (`null=True, blank=True, on_delete=SET_NULL`) to `ClearanceFileType` — matches Thosmamis's own `clearance_file_type` field exactly, including its optionality (not made required). New optional `clearance_sub_type` FK too. `skip_operations_stage`/`direct_to_finance_from_declaration` (real Thosmamis fields) not ported as literal booleans — see `rules.md` for why Freightbase's stage engine already subsumes them.

## 3. Data-flow maps (RULES.md §4 template)

### start_workflow / advance / assign (now authorization-gated)
- **Source:** `POST /api/v1/clearance-files/{id}/{start_workflow|advance|assign}/` via `ClearanceFileViewSet`
- **Used by:** nothing new reads this — the gate only restricts who can trigger the existing side effects (`ClearanceFile.start_workflow()`/`advance_stage()`/`assign()`, unchanged)
- **Altered by:** `apps/clearance/permissions.py::CanActOnClearanceFile.has_object_permission`, evaluated per-object via `ClearanceFileViewSet.get_object()` (DRF's standard object-permission check point, not a custom explicit call — see `design.md` §2 for why this matters for `assign`'s ownership-transfer edge case)
- **Final destination:** unchanged (`clearance_clearancefile`, `clearance_clearancestatusevent` tables)
- **Tenant isolation check:** unchanged — `assigned_to` is a FK to shared-schema `User`, but `ClearanceFile` itself is tenant-scoped, and the Declaration-HOD check resolves `DepartmentAssignment` (tenant-scoped, per Module 1 Phase D) for the correct tenant explicitly, not "any tenant this user happens to hold an HOD archetype in" — confirmed by a cross-tenant test (a user who's Declaration HOD in tenant A must not be treated as one when acting on a file in tenant B)

### File number allocation (replaced 2026-11-14 — number + year, counter-backed)
- **Source:** `ClearanceFile.save()`, on every create. `file_number`, `file_year` and `file_ref` are `editable=False` and read-only on the serializer, so no request value reaches them. An import may pass `file_number`/`file_year` explicitly; they are kept as given.
- **Used by:** `apps.sequences.services.next_number("clearance_file", year)` reads and locks the tenant's `NumberSequence` row for (`clearance_file`, year). The first time a year is used the row starts from `ClearanceFile.highest_number_used(year)` (all files, deleted included). Year is `timezone.localdate().year`.
- **Altered by:** 1. `sequences_numbersequence.last_value` +1 (row locked until the transaction ends). 2. `clearance_clearancefile` insert with `file_number` (integer), `file_year`, `file_ref` (`"406/2026"`), in the same transaction — a failed insert rolls the counter back.
- **Final destination:** `file_ref` is what lists, search (`?search=406/2026`), PDFs, transfer notifications and the analytics export show; `file_year` is a list filter. `GET/PATCH /api/v1/number-sequences/` shows and sets the next number (Owner/Admin/HOD).
- **Tenant isolation check:** `NumberSequence` is a tenant app table, so the counter lives in the tenant's own schema — `test_file_numbering_isolated_across_tenants`, `test_tenants_do_not_share_a_counter`. Uniqueness is the database's: `clearance_file_number_unique_per_year`.

### update_declaration_references (Phase B)
- **Source:** `PATCH /api/v1/clearance-files/{id}/declaration-references/` via `ClearanceFileViewSet` — same URL shape as Thosmamis's real endpoint
- **Used by:** nothing yet reads `file_reference_pad`/`file_reference_tansad` downstream
- **Altered by:** `ClearanceFile.update_declaration_references()`, gated by `CanActOnClearanceFile` — Thosmamis's real rule is stricter post-assignment (staff-holder-only, HOD blocked); not replicated since Freightbase's `assigned_to` model has no staff-vs-HOD holder distinction — see `rules.md`
- **Final destination:** `clearance_clearancefile.file_reference_pad`/`file_reference_tansad`
- **Tenant isolation check:** same as the actions above

### file_type: CharField choices → ClearanceFileType catalog (Phase C)
- **Source:** migration `clearance.0003_clearancefiletype_alter_clearancefile_file_type_and_more`, applied automatically to every tenant schema at creation
- **Used by:** `ClearanceFileViewSet`/`ClearanceFileSerializer`, new `ClearanceFileTypeViewSet`/`ClearanceSubFileTypeViewSet`, `apps/analytics/registry.py::_clearance_files`, `seed_demo.py`
- **Altered by:** a plain `AlterField` — no data-preserving `RunPython` step needed (the field is nullable, matching Thosmamis, and no tenant data exists yet)
- **Final destination:** `clearance_clearancefiletype`/`clearance_clearancesubfiletype` tables (new); `clearance_clearancefile.file_type_id`/`clearance_sub_type_id`
- **Tenant isolation check:** same schema-per-tenant guarantee as every other tenant-scoped model — confirmed by `test_clearance_file_type_isolated_across_tenants`

### ClearanceFileCreationDocument upload/list/delete (Phase D)
- **Source:** `POST/GET/DELETE /api/v1/clearance-file-creation-documents/` via `ClearanceFileCreationDocumentViewSet`
- **Used by:** nothing yet reads these downstream — an intake-time document packet, matching Thosmamis's live `ClearanceFileCreationDocument`
- **Altered by:** `ClearanceFileCreationDocumentViewSet.perform_create`/`perform_destroy`, both gated by `CanActOnClearanceFile.has_object_permission` evaluated against the document's parent `clearance_file` (not the document itself, which has no holder/assignment concept of its own)
- **Final destination:** `clearance_clearancefilecreationdocument` table; uploaded file to `clearance_files/creation_documents/` storage
- **Tenant isolation check:** `clearance_file` FK is tenant-scoped; `CanActOnClearanceFile` re-derives the permission for the request's own tenant same as every other action using it

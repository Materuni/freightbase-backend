# Module 3: Operations (Clearance) — Architecture

## 1. System context

`apps.clearance` (`ClearanceFile`, `ClearanceWorkflowType`, `ClearanceStage`, `ClearanceStatusEvent`) is `TENANT_APPS`. Phase A adds no new models — only a permission class (`apps/clearance/permissions.py`, new file) that reads `ClearanceFile.assigned_to` and, via `User.is_hod(tenant)` (Module 1) + `DepartmentAssignment.department.category` (Module 1 Phase D), resolves "is this user the Declaration HOD." No cross-schema concerns beyond what Module 1 already established for `is_hod()` (a shared-schema `User` method taking an explicit `tenant` argument).

**2026-08-10 correction:** until this date, this module's models lived in `apps.operations` — a single Freightbase app that had silently merged this module's domain with Module 4's (`Trip`/`TruckAssignment`), two domains Thosmamis keeps as entirely separate apps (`apps.clearance` and `apps.transportation`). A cross-cutting refactor split `apps.operations` into real `apps.clearance` and `apps.transportation` apps; every path/model reference in this file has been updated to match. See `memory.md`'s dated entry and `docs/gap-closure/README.md`'s cross-module findings for the full account.

## 2. Data model

No new fields or models this phase. `ClearanceFile.assigned_to` (existing) is the sole "current holder" signal — see `rules.md` for why a separate `FileTransfer` history model was considered and not built.

## 3. Data-flow maps (RULES.md §4 template)

### start_workflow / advance / assign (now authorization-gated)
- **Source:** `POST /api/v1/clearance-files/{id}/{start_workflow|advance|assign}/` via `ClearanceFileViewSet`
- **Used by:** nothing new reads this — the gate only restricts who can trigger the existing side effects (`ClearanceFile.start_workflow()`/`advance_stage()`/`assign()`, unchanged)
- **Altered by:** `apps/clearance/permissions.py::CanActOnClearanceFile.has_object_permission`, evaluated per-object via `ClearanceFileViewSet.get_object()` (DRF's standard object-permission check point, not a custom explicit call — see `design.md` §2 for why this matters for `assign`'s ownership-transfer edge case)
- **Final destination:** unchanged (`clearance_clearancefile`, `clearance_clearancestatusevent` tables)
- **Tenant isolation check:** unchanged — `assigned_to` is a FK to shared-schema `User`, but `ClearanceFile` itself is tenant-scoped, and the Declaration-HOD check resolves `DepartmentAssignment` (tenant-scoped, per Module 1 Phase D) for the correct tenant explicitly, not "any tenant this user happens to hold an HOD archetype in" — confirmed by a cross-tenant test (a user who's Declaration HOD in tenant A must not be treated as one when acting on a file in tenant B)

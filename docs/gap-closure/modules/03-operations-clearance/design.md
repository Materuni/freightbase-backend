# Module 3: Operations (Clearance) — Design

## 1. The rule, translated to Freightbase's model shape

Thosmamis's `ClearanceStatusService.update_status` (read in full during re-verification):

> Before a file's first transfer: only the Declaration HOD may update status. After a first transfer exists: only the current holder (`TransferService.get_current_holder`, derived from the last `FileTransfer` row) may.

Freightbase has no `FileTransfer` model (see `rules.md` for why one wasn't built this phase) — `ClearanceFile.assigned_to` is the direct equivalent of "current holder," and "no transfer yet" maps to `assigned_to is None`. Translated rule:

| `assigned_to` | Who may call `start_workflow` / `advance` / `assign` |
|---|---|
| `None` (never assigned) | The Declaration HOD (`user.is_hod(tenant)` and `user.department_assignment.department.category == "declaration"`) |
| set | The current holder (`file.assigned_to_id == request.user.id`) only |

**Added, not in Thosmamis's literal `update_status` check:** platform-admin and Owner/Admin (`IsOwnerOrHOD`-equivalent) always pass, as a break-glass path. Thosmamis's *sibling* rule for PATCHing file metadata (`TransferService.user_may_edit_clearance_metadata_before_first_transfer`) explicitly allows a superuser/MD bypass; the status-update rule itself doesn't mention one, but leaving Freightbase's tenants with zero recovery path if a declaration department is misconfigured or a holder goes unavailable is worse than a narrow, audited owner-level override. This is an adaptation, not a literal port — documented here rather than silently added.

## 2. Implementation shape

`apps/operations/permissions.py::CanActOnClearanceFile` — a DRF object permission (`has_object_permission`), not a plain `has_permission`. This matters specifically for `assign`: the check must run against the file's state *before* the action changes `assigned_to`, so a first-time assignment is gated by "are you Declaration HOD" and a re-assignment is gated by "are you the current holder" — using `get_object()`'s standard object-permission check point (already how `ClearanceFileViewSet.get_object()` behaves for any detail action) gets this ordering for free, no explicit before/after handling needed in the view.

```
ClearanceFileViewSet.get_permissions():
  if action in ("start_workflow", "advance", "assign"):
      -> [IsAuthenticated, IsTenantMember, CanActOnClearanceFile]
  else:
      -> [IsAuthenticated, IsTenantMember]  # unchanged for plain CRUD
```

Plain CRUD (list/retrieve/create/update/delete) stays `IsTenantMember` — the flat file's Phase A checklist scopes the P0 gap to `advance`/`assign`/`start_workflow` specifically (the three actions with real side effects on workflow state), not general file editing. Thosmamis's own, softer PATCH-metadata rule (`user_may_edit_clearance_metadata_before_first_transfer`) is a related-but-separate concern, not ported this phase — see `rules.md`.

## 3. Edge cases

- **No Declaration department configured for this tenant, or no one holds the HOD archetype in it.** Every `assigned_to is None` file becomes unactionable except via the Owner/Admin break-glass path. Documented as an expected consequence, not a bug — a tenant running this module needs a Declaration department set up, same as Thosmamis requires a real `DepartmentHOD` row to exist for `TransferService.get_hod_for_department` to resolve anything.
- **A user is Declaration HOD in tenant A and a plain member in tenant B.** `is_hod(tenant)` and `DepartmentAssignment` are both resolved for the specific tenant on the request, never globally — same tenant-scoping discipline as every other archetype check in this program (Module 1's `is_hod`/`is_finance` tests already establish this pattern; Module 3 reuses it, doesn't reinvent it).
- **A user has no `DepartmentAssignment` at all.** Treated as "not Declaration HOD" (an `AttributeError`/`DoesNotExist` on the reverse `OneToOneField` is caught, not propagated as a 500) — a user with no department assignment can't be the Declaration HOD by definition.

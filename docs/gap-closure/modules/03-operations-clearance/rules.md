# Module 3: Operations (Clearance) — Module-Specific Rules

Adds to (never weakens) the program-wide `../../RULES.md`.

## Decision: no `FileTransfer` history model this phase

The flat file left this as an open question ("Decide: port Thosmamis's full `FileTransferViewSet`-style history... or keep `assigned_to` plus the existing `ClearanceStatusEvent` audit trail"). Decided: **keep `assigned_to` + `ClearanceStatusEvent`, do not build a transfer-log model.**

Why: Thosmamis's `TransferService` is not just a history log — it's a full department-routing workflow (accept/reject transfers, submit-to-HOD with department-lane inference, notification payloads keyed to transfer type). Porting it faithfully would mean also porting `DepartmentHOD`, lane-inference logic, and an accept/reject sub-workflow — a much larger build than what Phase A's actual gap (authorization, not missing history) calls for. `ClearanceStatusEvent` already records `changed_by` on every stage transition, which reconstructs "who touched this file when" for audit purposes even without a dedicated transfer-log row. Per the flat file's own recommendation ("check whether Thosmamis users actually use the transfer history as its own report before porting it") — there's no signal available this session that a report specifically needs `FileTransfer`'s richer shape (from/to department, transfer type, accept/reject state) rather than what `ClearanceStatusEvent` already provides. Revisit if a real reporting requirement surfaces.

## Decision: Phase A's gate does not cover plain CRUD

Thosmamis has a second, softer permission function (`TransferService.user_may_edit_clearance_metadata_before_first_transfer`) gating who can `PATCH` a file's metadata pre-transfer — broader than just Declaration HOD (also allows secretary/superuser/MD, and denies non-Declaration HODs specifically). This is a **different** rule from the status-update rule Phase A ports, and the flat file's own P0 finding is scoped to `advance`/`assign`/`start_workflow` specifically ("any active tenant member can advance or reassign any file"), not general file editing. Left plain CRUD on `IsTenantMember` — revisit only if a real gap in file-metadata editing surfaces, don't preemptively port a second permission rule the flat file didn't flag as the P0 issue.

## Break-glass addition, documented

`CanActOnClearanceFile` allows platform-admin and Owner/Admin (`IsOwnerOrHOD`-equivalent) through regardless of the Declaration-HOD/holder check — not present in Thosmamis's literal `ClearanceStatusService.update_status`, but present in its sibling metadata-edit rule as a superuser/MD bypass. Added here so a tenant isn't permanently stuck if its Declaration department is misconfigured or a holder is unavailable — an explicit adaptation, not a Thosmamis-parity gap. See `design.md` §1 for the full reasoning.

# Module 3: Operations (Clearance) — PRD

**Status:** 🟢 Feature-complete for documented scope — all four phases (A–D) done. `submit`/`transfer` were re-verified as real but deliberately not built, same standing reason as the "no `FileTransfer`" decision — see `rules.md`, not a gap.

**Last verified against live code:** 2026-08-10, re-verification pass (Thosmamis's `clearance_status_service.py`, `transfer_service.py`, `apps/clearance/models/clearance_file.py`, `apps/clearance/views/clearance_file_views.py`, migration `0008_clearancefiletype_routing_policy.py` all read in full against the correct repo, `thosmamis_backend` — see `rules.md` for a session note about an earlier pass against the wrong repo that was fully reverted); Phases A, B, C, and D implemented same day

## 1. Why this module matters

This is the one module in the whole gap-closure program where Freightbase's design is already ahead of Thosmamis's — `ClearanceWorkflowType`/`ClearanceStage`/`ClearanceStatusEvent` is a genuinely better, tenant-configurable stage engine than Thosmamis's hardcoded status enum. But the audit found a real, live authorization gap underneath that better design: `start_workflow`/`advance`/`assign` are callable by **any active tenant member**, with no role or ownership check at all. Thosmamis's equivalent (`ClearanceStatusService.update_status`) enforces a real business rule — before a file has been assigned, only the Declaration HOD may act on it; once assigned, only the current holder may. This is the same category of finding as Module 8's cash-payment gap: a module that looks complete from its tracker status hiding a functional gap that only shows up once you read the authorization path, not just the model.

## 2. Scope

**In scope for this round of work (Phase A only):**
- Port the Declaration-HOD-before-assignment / current-holder-after-assignment rule into `start_workflow`/`advance`/`assign`
- Resolve the transfer-history-vs-single-assignee design question the flat file left open (see `rules.md` — decided: keep `assigned_to` + the existing `ClearanceStatusEvent` audit trail, do not build a separate transfer-log model this phase)
- Full test coverage: non-holder denied, Declaration HOD can act pre-assignment, non-Declaration-HOD cannot, ownership transfer correctly re-gates subsequent actions, owner/admin break-glass, cross-tenant isolation

**Out of scope, permanently (not deferred — see `rules.md` for the re-verification behind each):**
- A full `FileTransfer`-style transfer-history model, and the `submit`/`transfer` actions built on top of it — Thosmamis's version is a much larger department-routing build than this program's actual gap-closure scope calls for; `ClearanceStatusEvent` already covers the audit-trail need. Revisit if a real tenant reporting need surfaces.

## 3. User stories

- As a Declaration HOD, I need to be the only one who can start a clearance file's workflow before it's been assigned to anyone, so that files can't be pushed into a workflow by whoever happens to open them first.
- As the current holder of a clearance file, I need to be the only one who can advance its stage or reassign it, so that a file "belongs" to exactly one person's queue at a time, matching how the business actually operates.
- As an Owner/Admin, I need a break-glass path to act on a stuck file even outside the normal holder chain, so that an edge case (holder unavailable, department misconfigured) doesn't permanently block a file.

## 4. Acceptance criteria

- [x] Only the correct role (Declaration HOD pre-assignment, current holder post-assignment) can advance, assign, or start a workflow on a clearance file — verified by tests, not just by the model existing. (Phase A)
- [x] A clearance file created in Freightbase captures every field a Thosmamis clearance officer would expect to see. (Phase B)
- [x] File numbering never collides under concurrent creation within a tenant, and resets correctly per year. (Phase B — concurrency test + per-tenant-isolation test)
- [x] The stage-engine replaces Thosmamis's hardcoded routing without loss of capability. (Phase C — confirmed the routing flags are real; Freightbase's dynamic stage engine already expresses the same behavior without needing them, see `rules.md`)
- [x] A clearance file's intake document packet can be captured and is scoped to the correct file. (Phase D — `ClearanceFileCreationDocument`)

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 Phase A (role layer) | `is_hod()` archetype check | Met |
| Module 1 Phase D (Department/DepartmentAssignment) | Declaration-HOD resolution needs a user's department + its `category` | Met — `Department.CATEGORY_CHOICES` already includes `"declaration"` (built with this exact use case in mind) |

| Blocks | Why |
|---|---|
| Nothing new this phase | Phase A is a pure authorization tightening, no new model other modules would reference |

## 6. Success metrics

- Zero instances of a clearance file being advanced or reassigned by someone who isn't its Declaration-HOD-or-holder — verified by the negative-case tests, not just manual QA.

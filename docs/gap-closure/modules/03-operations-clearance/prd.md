# Module 3: Operations (Clearance) — PRD

**Status:** 🟡 Partial — Phase A (status-update authorization, P0) complete; Phases B (file model depth), C (file type catalog), D (supporting workflows) not started

**Last verified against live code:** 2026-08-10, re-verification pass (Thosmamis's `clearance_status_service.py`, `transfer_service.py` read in full); Phase A implemented same day

## 1. Why this module matters

This is the one module in the whole gap-closure program where Freightbase's design is already ahead of Thosmamis's — `ClearanceWorkflowType`/`ClearanceStage`/`ClearanceStatusEvent` is a genuinely better, tenant-configurable stage engine than Thosmamis's hardcoded status enum. But the audit found a real, live authorization gap underneath that better design: `start_workflow`/`advance`/`assign` are callable by **any active tenant member**, with no role or ownership check at all. Thosmamis's equivalent (`ClearanceStatusService.update_status`) enforces a real business rule — before a file has been assigned, only the Declaration HOD may act on it; once assigned, only the current holder may. This is the same category of finding as Module 8's cash-payment gap: a module that looks complete from its tracker status hiding a functional gap that only shows up once you read the authorization path, not just the model.

## 2. Scope

**In scope for this round of work (Phase A only):**
- Port the Declaration-HOD-before-assignment / current-holder-after-assignment rule into `start_workflow`/`advance`/`assign`
- Resolve the transfer-history-vs-single-assignee design question the flat file left open (see `rules.md` — decided: keep `assigned_to` + the existing `ClearanceStatusEvent` audit trail, do not build a separate transfer-log model this phase)
- Full test coverage: non-holder denied, Declaration HOD can act pre-assignment, non-Declaration-HOD cannot, ownership transfer correctly re-gates subsequent actions, owner/admin break-glass, cross-tenant isolation

**Explicitly out of scope for this round (tracked, not forgotten):**
- Phase B (file model depth — reference fields, financial fields, per-tenant sequential file numbering)
- Phase C (file type/sub-type catalog replacing the fixed `file_type` choices field)
- Phase D (creation-document capture, `submit` action)
- A full `FileTransfer`-style transfer-history model — deliberately not built this phase, see `rules.md`. Revisit if a real tenant reporting need for "who held this file and when, beyond what `ClearanceStatusEvent` already captures" surfaces.

## 3. User stories

- As a Declaration HOD, I need to be the only one who can start a clearance file's workflow before it's been assigned to anyone, so that files can't be pushed into a workflow by whoever happens to open them first.
- As the current holder of a clearance file, I need to be the only one who can advance its stage or reassign it, so that a file "belongs" to exactly one person's queue at a time, matching how the business actually operates.
- As an Owner/Admin, I need a break-glass path to act on a stuck file even outside the normal holder chain, so that an edge case (holder unavailable, department misconfigured) doesn't permanently block a file.

## 4. Acceptance criteria

- [x] Only the correct role (Declaration HOD pre-assignment, current holder post-assignment) can advance, assign, or start a workflow on a clearance file — verified by tests, not just by the model existing. (Phase A)
- [ ] A clearance file created in Freightbase captures every field a Thosmamis clearance officer would expect to see. (Phase B, deferred)
- [ ] File numbering never collides under concurrent creation within a tenant, and resets correctly per year. (Phase B, deferred)
- [ ] The stage-engine replaces Thosmamis's hardcoded routing without loss of capability (documented decision in place). (Phase C, deferred — decision drafted in the flat file, not yet implemented)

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

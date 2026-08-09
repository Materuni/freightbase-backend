# Module 3: Operations (Clearance)

**Status:** 🟡 Partial — workflow engine ahead of Thosmamis, but missing status-update authorization (P0) and file data model behind
**Owner:** _unassigned_
**Thosmamis reference:** `apps/clearance/{models/{clearance_file.py, clearance_status.py, chain.py, file_transfer.py}, views/{clearance_file_views.py, file_transfer_views.py, catalog_views.py}, services/{clearance_status_service.py, transfer_service.py}}`
**Freightbase location:** `apps/operations/{models/{clearance_file.py, clearance_workflow.py}, views/{clearance_files.py, clearance_workflow.py}}`
**Verification:** models + views + service layer read directly in both repos

## Current state in Freightbase — the one module where the copy is ahead of the original, with one important caveat found in the views

Freightbase's `ClearanceWorkflowType` + `ClearanceStage` (ordered, per-stage `sla_hours`) + `ClearanceStatusEvent` (immutable audit trail) is a genuinely better design than Thosmamis's hardcoded `FILE_STATUS_CHOICES` enum. Tenants can define their own pipeline shape without a code change — this is worth keeping and building on, not replacing. The `ClearanceFileViewSet` already has working `start_workflow`, `advance`, and `assign` actions with real model logic behind them (`ClearanceFile.start_workflow()`/`advance_stage()`/`assign()`), which is more built than a models-only read suggested.

**The caveat:** none of those three actions enforce *who* is allowed to call them beyond `IsAuthenticated, IsTenantMember` — any active member of the tenant can advance or reassign any file. Thosmamis's equivalent (`ClearanceStatusService.update_status`) enforces a specific, real business rule read directly from `clearance_status_service.py`: **before a file's first transfer, only the Declaration HOD may update its status; after that, only the file's current holder (determined from transfer history via `TransferService.get_last_transfer`) may.** This is a genuine authorization gap, not a cosmetic one — it's the kind of thing that looks fine in a demo and becomes a real problem once two departments are actually relying on "only I can touch a file that's mine" being true.

Thosmamis's assignment model is also structurally different, not just stricter: it's a **transfer history** (`file_transfer.py` + `FileTransferViewSet`, read-only, audit-style) from which "current holder" is derived, versus Freightbase's single `assigned_to` FK with no history of who held the file before. Decide explicitly whether Freightbase needs the fuller transfer-log model or whether `assigned_to` plus the existing `ClearanceStatusEvent` audit trail is sufficient — see the new decision below.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| File identity | `file_name` auto-composed as `number/year/client`, `file_number` + `file_year_created` with per-year sequential allocation (`_next_file_number`, concurrency-safe via `select_for_update`) | `file_number` as a plain unique CharField, no auto-numbering scheme | P1 |
| Reference fields | `file_reference_pad`, `file_reference_tansad`, `bill_of_lading`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis` | Only `bl_number` | P1 |
| Financial fields on file | `quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate` | None (`currency` only) | P1 |
| Field-level financials vs. actual spend | The fields above are the client-billing side (what's charged); *operational* spend against a file (customs duty, agent fees paid out) routes through `cash_management.CashRequest.clearance_file` | `CashRequest.clearance_file` FK already exists (see Module 8) — so once Module 8's fund-validation gap is closed, file-level operational expenses will correctly attach here with no further work in this module | — informational: don't duplicate expense-tracking fields on `ClearanceFile` itself, they belong in Module 8 |
| File type / sub-type catalog | `ClearanceFileType` + `ClearanceSubFileType`, tenant-definable, with `skip_operations_stage` / `direct_to_finance_from_declaration` routing flags | `file_type` is a fixed choices field; no sub-type; no routing flags | P1 — decide whether routing flags are still needed given the new stage-engine (see decision below) |
| Creation documents | `ClearanceFileCreationDocument` — intake packet captured at file-creation time, tracked separately from later module documents | Relies on generic `documents` app only | P2 |
| File transfer / reassignment | `file_transfer.py` + `FileTransferViewSet` (read-only audit log) — full transfer history, "current holder" derived from it | `assigned_to` FK only — single current assignee, no history of prior holders | P1 |
| **Status-update authorization** | `ClearanceStatusService.update_status`: pre-first-transfer → Declaration-HOD-only; post-transfer → current-holder-only, enforced server-side | **None** — `advance`/`assign`/`start_workflow` are callable by any active tenant member, no role or ownership check | **P0** — this is an authorization gap, not a missing feature |
| `submit` action | `ClearanceFileViewSet.submit` — explicit file-readiness/lock step before workflow entry | Not present | P2 |
| `update_declaration_references` action | Dedicated PATCH action for PAD/TANSAD references, gated by `can_manage_declaration_references` permission | Reference fields (Phase A below) have no dedicated action/permission yet | P2 (depends on Phase A fields existing first) |
| Priority | `Standard/High/Urgent` | `standard` choices present — verify parity | P2 (likely fine) |

## Tenant-configuration decisions

- [ ] **File numbering scheme.** Thosmamis's `number/year/client` format with per-year sequential allocation is specific to how this business (and likely Tanzanian/Zambian clearance conventions) operates. Decide: make the numbering *format* tenant-configurable (some clients may want their own scheme), or keep Thosmamis's format as the default and only make the *starting sequence* configurable. Recommend the latter for launch — full format configurability is a Phase 3+ nicety.
- [ ] **Routing flags vs. stage engine.** Thosmamis's `skip_operations_stage` / `direct_to_finance_from_declaration` are workarounds for a hardcoded status enum. Freightbase's `ClearanceStage` ordering already lets a tenant define a workflow that skips a stage entirely (just don't include it in that `ClearanceWorkflowType`'s stage list). Decide explicitly: does Freightbase still need per-file-type routing flags, or does defining multiple `ClearanceWorkflowType`s (one per file type, each with its own stage list) fully replace the need? Recommend the latter — don't reproduce a hardcoded-era workaround inside a system built specifically to not need it.
- [ ] **File type/sub-type catalog.** Should be tenant-definable data (not hardcoded choices), consistent with how `ClearanceWorkflowType` already works — a `ClearanceFileType` model FK'd to a default `ClearanceWorkflowType`.
- [ ] **Transfer history vs. single assignee.** Decide: port Thosmamis's full `FileTransferViewSet`-style history (needed if "who held this file and when" is a real audit/reporting requirement), or keep `assigned_to` + rely on `ClearanceStatusEvent`'s existing audit trail (each stage-entry event already records `changed_by`, which may be enough to reconstruct holder history without a dedicated transfer log). Recommend checking whether Thosmamis users actually use the transfer history as its own report before porting it as a separate model — it may be fully reconstructable from stage events plus `assigned_to` changes if those are also logged as events.

## Implementation checklist

**Phase A — Status-update authorization (do first — this is the P0 security/business-rule gap)**
- [ ] Port the Declaration-HOD-before-first-transfer / current-holder-after rule into `advance`/`assign` (or a new `update_status` action if Freightbase's status model diverges enough to need one) — depends on Module 1 Phase A's role-permission layer existing first
- [ ] Decide the transfer-history-vs-single-assignee question above and implement accordingly
- [ ] Tests: non-holder cannot advance/assign a file; Declaration HOD can act pre-first-assignment; ownership transfers correctly gate subsequent actions

**Phase B — File model depth**
- [ ] Add reference fields (`file_reference_pad`, `file_reference_tansad`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis`) to `ClearanceFile`
- [ ] Add financial fields (`quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate`)
- [ ] Implement per-tenant, per-year sequential file numbering with concurrency-safe allocation (port `_next_file_number` pattern)
- [ ] `update_declaration_references` action + `can_manage_declaration_references`-equivalent permission
- [ ] Migration

**Phase C — File type catalog**
- [ ] `ClearanceFileType` model (tenant-scoped, FK to default `ClearanceWorkflowType`), replacing the fixed `file_type` choices field
- [ ] `ClearanceSubFileType` if needed (confirm with business whether sub-types are actually used day-to-day or were a Thosmamis-specific artifact)
- [ ] Data migration path for existing `file_type` choice values → new catalog rows
- [ ] Decide and implement the routing-flags-vs-stage-engine question above; document the decision in this file once made

**Phase D — Supporting workflows**
- [ ] `ClearanceFileCreationDocument` model + endpoint for intake-time document capture
- [ ] `submit` action (file-readiness/lock step) if confirmed as a real workflow requirement, not just a Thosmamis UI artifact
- [ ] Tests: file numbering under concurrent creation, stage transitions respecting `sla_hours`, cross-tenant isolation for clearance files and workflow types

## Acceptance criteria
- [ ] Only the correct role (Declaration HOD pre-assignment, current holder post-assignment) can advance or reassign a clearance file — verified by tests, not just by the model existing
- [ ] A clearance file created in Freightbase captures every field a Thosmamis clearance officer would expect to see
- [ ] File numbering never collides under concurrent creation within a tenant, and resets correctly per year
- [ ] The stage-engine replaces Thosmamis's hardcoded routing without loss of capability (documented decision in place)

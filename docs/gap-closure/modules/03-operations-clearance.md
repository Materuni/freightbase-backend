# Module 3: Operations (Clearance)

**Status:** 🟡 Partial — workflow engine ahead of Thosmamis, file data model behind
**Owner:** _unassigned_
**Thosmamis reference:** `apps/clearance/models/{clearance_file.py, clearance_status.py, chain.py, file_transfer.py}`
**Freightbase location:** `apps/operations/models/{clearance_file.py, clearance_workflow.py}`

## Current state in Freightbase — the one module where the copy is ahead of the original

Freightbase's `ClearanceWorkflowType` + `ClearanceStage` (ordered, per-stage `sla_hours`) + `ClearanceStatusEvent` (immutable audit trail) is a genuinely better design than Thosmamis's hardcoded `FILE_STATUS_CHOICES` enum. Tenants can define their own pipeline shape without a code change — this is worth keeping and building on, not replacing.

What's thinner is the `ClearanceFile` record itself and the routing rules Thosmamis encodes on top of its status system.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| File identity | `file_name` auto-composed as `number/year/client`, `file_number` + `file_year_created` with per-year sequential allocation (`_next_file_number`, concurrency-safe via `select_for_update`) | `file_number` as a plain unique CharField, no auto-numbering scheme | P1 |
| Reference fields | `file_reference_pad`, `file_reference_tansad`, `bill_of_lading`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis` | Only `bl_number` | P1 |
| Financial fields on file | `quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate` | None (`currency` only) | P1 |
| File type / sub-type catalog | `ClearanceFileType` + `ClearanceSubFileType`, tenant-definable, with `skip_operations_stage` / `direct_to_finance_from_declaration` routing flags | `file_type` is a fixed choices field; no sub-type; no routing flags | P1 — decide whether routing flags are still needed given the new stage-engine (see decision below) |
| Creation documents | `ClearanceFileCreationDocument` — intake packet captured at file-creation time, tracked separately from later module documents | Relies on generic `documents` app only | P2 |
| File transfer / reassignment | `file_transfer.py` — explicit reassignment-between-staff workflow | Not confirmed present — verify | P1 |
| Priority | `Standard/High/Urgent` | `standard` choices present — verify parity | P2 (likely fine) |

## Tenant-configuration decisions

- [ ] **File numbering scheme.** Thosmamis's `number/year/client` format with per-year sequential allocation is specific to how this business (and likely Tanzanian/Zambian clearance conventions) operates. Decide: make the numbering *format* tenant-configurable (some clients may want their own scheme), or keep Thosmamis's format as the default and only make the *starting sequence* configurable. Recommend the latter for launch — full format configurability is a Phase 3+ nicety.
- [ ] **Routing flags vs. stage engine.** Thosmamis's `skip_operations_stage` / `direct_to_finance_from_declaration` are workarounds for a hardcoded status enum. Freightbase's `ClearanceStage` ordering already lets a tenant define a workflow that skips a stage entirely (just don't include it in that `ClearanceWorkflowType`'s stage list). Decide explicitly: does Freightbase still need per-file-type routing flags, or does defining multiple `ClearanceWorkflowType`s (one per file type, each with its own stage list) fully replace the need? Recommend the latter — don't reproduce a hardcoded-era workaround inside a system built specifically to not need it.
- [ ] **File type/sub-type catalog.** Should be tenant-definable data (not hardcoded choices), consistent with how `ClearanceWorkflowType` already works — a `ClearanceFileType` model FK'd to a default `ClearanceWorkflowType`.

## Implementation checklist

**Phase A — File model depth**
- [ ] Add reference fields (`file_reference_pad`, `file_reference_tansad`, `other_reference`, `sub_client`, `client_invoice_number`, `container_or_chasis`) to `ClearanceFile`
- [ ] Add financial fields (`quotation_agreed`, `agency_fee`, `debt_note`, `dollar_rate`)
- [ ] Implement per-tenant, per-year sequential file numbering with concurrency-safe allocation (port `_next_file_number` pattern)
- [ ] Migration

**Phase B — File type catalog**
- [ ] `ClearanceFileType` model (tenant-scoped, FK to default `ClearanceWorkflowType`), replacing the fixed `file_type` choices field
- [ ] `ClearanceSubFileType` if needed (confirm with business whether sub-types are actually used day-to-day or were a Thosmamis-specific artifact)
- [ ] Data migration path for existing `file_type` choice values → new catalog rows
- [ ] Decide and implement the routing-flags-vs-stage-engine question above; document the decision in this file once made

**Phase C — Supporting workflows**
- [ ] `ClearanceFileCreationDocument` model + endpoint for intake-time document capture
- [ ] File transfer/reassignment model + endpoint (who a file is currently assigned to, and a change-of-assignment audit trail — likely composable with `ClearanceStatusEvent`)
- [ ] Tests: file numbering under concurrent creation, stage transitions respecting `sla_hours`, cross-tenant isolation for clearance files and workflow types

## Acceptance criteria
- [ ] A clearance file created in Freightbase captures every field a Thosmamis clearance officer would expect to see
- [ ] File numbering never collides under concurrent creation within a tenant, and resets correctly per year
- [ ] The stage-engine replaces Thosmamis's hardcoded routing without loss of capability (documented decision from Phase B in place)

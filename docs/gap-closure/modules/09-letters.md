# Module 9: Letters

**Status:** 🟢 Near-complete
**Owner:** _unassigned_
**Thosmamis reference:** `apps/letters/models/{category.py, letter.py, organization.py, reference.py}`
**Freightbase location:** `apps/letters/models/{category.py, letter.py, organization.py}`

## Current state in Freightbase

`LetterCategory`, `Letter`, `Organization`, `Address` all exist and track Thosmamis closely — reference numbering, approval status, signed/sent dates, language choice, organization directory with default-address flagging. This is genuinely close to parity; treat remaining items as a punch list, not a rebuild.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| `Reference` model | Standalone reference log (department, number, date, subject, description) — appears to be a broader reference-tracking log beyond just letters | Not present | P2 — confirm with business whether this is actually used independently of `Letter.reference_number`, or was superseded |
| Referenced letters | `referenced_letters` M2M — letters can cite other letters | Not present | P2 |
| Attention / CC organizations | `att_organizations`, `cc_organizations` M2M | Not present | P1 — letters commonly need CC recipients |
| Auto-generated flag | `auto_generated_letter` — distinguishes system-generated letters (e.g. from a workflow event) from manually authored ones | Not present | P2 |
| Contact person / department name on letter | `contact_person_department_name` | Not present | P2 |
| Free-text notes | `notes` | Not present | P2 |
| Rejection reasoning field naming | `rejection_reasoning` | `rejection_reason` (equivalent, just renamed) | — |

## Tenant-configuration decisions
- [ ] None — this module is entirely structural, no business-rule configurability needed. Straight port of remaining fields.

## Implementation checklist
- [ ] Add `att_organizations` and `cc_organizations` M2M fields to `Letter`
- [ ] Add `auto_generated_letter`, `contact_person_department_name`, `notes` fields
- [ ] Confirm with business whether `Reference` (standalone log) and `referenced_letters` (M2M) are needed; if yes, port both
- [ ] Migration, serializer updates
- [ ] Tests: letter creation with CC/attention organizations, auto-generated flag set correctly when triggered by a workflow event (once any module emits letters automatically)

## Acceptance criteria
- [ ] A letter can carry CC/attention recipients and all metadata a Thosmamis-originated letter would have

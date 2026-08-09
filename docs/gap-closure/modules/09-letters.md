# Module 9: Letters

**Status:** 🟢 Near-complete
**Owner:** _unassigned_
**Thosmamis reference:** `apps/letters/{models/{category.py, letter.py, organization.py, reference.py}, views/{letter_views.py, category_views.py, organization_views.py, reference_views.py}}`
**Freightbase location:** `apps/letters/{models/{category.py, letter.py, organization.py}, views/{letter.py, category.py, organization.py}}`
**Verification:** models + views read directly in both repos — confirmed near-complete at the action level too, the best-verified "near-complete" rating in this audit

## Current state in Freightbase

`LetterCategory`, `Letter`, `Organization`, `Address` all exist and track Thosmamis closely — reference numbering, approval status, signed/sent dates, language choice, organization directory with default-address flagging. **Confirmed by reading the view code:** `LetterViewSet` already has working `approve`/`reject`/`sign`/`mark_sent` actions with real model-level validation (`letter.approve()`/`.reject()`/`.sign()`/`.mark_sent()` each raise `ValueError` on an invalid transition, caught and returned as a 400) — this functionally matches Thosmamis's `LetterApprovalView`/`LetterSignatureView`/`LetterMarkAsSentView` trio. This module's "near-complete" rating is the most solidly verified of any module in this audit — remaining items really are a punch list, not a rebuild, and the fields identified in the original models-only pass still stand as the actual remaining gap.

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

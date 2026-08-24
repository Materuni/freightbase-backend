# Shehena AI & Intelligence Strategy

**Status:** Living strategy document (planning phase — not yet implemented)  
**Last updated:** 2026-08-21  
**Related plan:** `.cursor/plans/ai_features_strategy_5461450c.plan.md`  
**Product:** Shehena (Freightbase) — multi-tenant C&F + haulage ERP for Tanzania/East Africa

---

## 1. Purpose of this document

This document is the **canonical reference** for AI features, customs cargo visibility, and future intelligence capabilities on Shehena. It exists so that:

- Product and engineering share one vocabulary for what we are building and why
- New team members understand the strategy without re-reading chat history
- Implementation phases can be picked up independently with clear acceptance criteria
- Future integrations (TRA API, TPA port feed, WhatsApp) plug into a **designed extension point**, not ad-hoc code

---

## 2. Strategic principle

**Do not compete on "we have AI."** Compete on **eliminating manual work that kills C&F and haulage margins.**

Shehena's unfair advantage is owning the **full operational graph**:

```
Client → ClearanceFile → CashRequest / Invoice
                      → InBondFile / ExBondFile
                      → Trip → FuelCheckpoint → TruckAssignment
```

AI and intelligence features must **connect these modules**, not sit as a generic chatbot sidebar.

---

## 3. The "two worlds" problem (why Customs Cargo Visibility matters)

### Today

| World | System | What staff see |
|-------|--------|----------------|
| **Office operations** | Shehena | File opened, assigned to Jane, stage "Customs Declaration", PAD/TANSAD numbers, expenses, documents |
| **Government customs** | TANESW / NTANCIS (`tanesw.tra.go.tz`) | Declaration submitted, customs query (IQS), duty assessed, duty paid, release order |

Staff with TANESW login check customs progress **outside Shehena**. MD, finance, and client service staff **call declaration team** for updates. Clients **call the agent** repeatedly.

### Tomorrow (target state)

One clearance file page shows **the full cargo story** — office workflow + customs milestones + downstream transport/bond — in plain language.

---

## 4. Customs Cargo Visibility — detailed specification

Customs Cargo Visibility is **three cooperating features**, not one. Each can ship independently.

| Sub-feature | Who acts | AI role | Ships in |
|-------------|----------|---------|----------|
| **A. Unified Cargo Timeline** | System displays | Optional plain-language summary | Phase 1c |
| **B. Manual NTANCIS Status Sync** | Declaration staff | None | Phase 1c |
| **C. AI TRA Notification Parser** | Staff confirms AI suggestion | Extract + match + suggest | Phase 1c |

---

### 4A. Unified Cargo Timeline

#### What it is

A new section (or tab) on the clearance file detail page ([`clearance/[id]/page.tsx`](../../Frontend/freightbase-frontend/src/app/(app)/clearance/[id]/page.tsx)) showing **all events** affecting this cargo in chronological order.

#### What it is NOT

- Not GPS tracking (we have no telematics)
- Not automatic TANESW login
- Not a replacement for internal workflow (`file_status`, transfers, operational status)

#### Event sources merged into one feed

| Source type | Existing Shehena data | New data |
|-------------|----------------------|----------|
| **Internal — workflow** | `file_status`, `ClearanceStatusEvent` (stage moves) | — |
| **Internal — operational** | `ClearanceOperationalStatusEvent` via `ClearanceStatusCatalog` | — |
| **Internal — references** | PAD/TANSAD set via `update_declaration_references` | Auto-event: "References registered" |
| **Customs** | — | `CustomsStatusEvent` (manual or AI-parsed) |
| **Port** (future v2) | — | Manual or TPA feed |
| **Transport** (future v2) | Linked `Trip` lifecycle events | Via `CargoTrackingLink` |
| **Bond** (future v2) | Linked `InBondFile` chassis events | Via `CargoTrackingLink` |

#### Plain language rule

Every event displays a **human-readable label**, not internal codes.

| Internal / technical | Plain language shown to user |
|---------------------|------------------------------|
| `file_status=Pending_under_finance` | Waiting for finance approval |
| Operational status `ASSESSMENT ISSUED` | Customs duty assessed |
| `CustomsStatusEvent: IQS_QUERY` | Customs raised a query — action required |
| `CustomsStatusEvent: RELEASED` | Cargo cleared — release order issued |

#### Example timeline (CF-2025-0042, ABC Imports, MSCU1234567)

```
Fri 16 Aug, 09:00   [OFFICE]     File CF-2025-0042 opened for ABC Imports
Fri 16 Aug, 10:30   [OFFICE]     Assigned to Jane Doe (Declaration)
Mon 19 Aug, 08:30   [CUSTOMS]    PAD registered: PAD-2025-00456
Mon 19 Aug, 09:00   [CUSTOMS]    TANSAD lodged: TSD-2025-00891
Mon 19 Aug, 14:00   [OFFICE]     Moved to stage "Duty Assessment"
Tue 20 Aug, 11:15   [CUSTOMS]    Customs query — missing TMDA import permit
                     Source: TRA SMS (confirmed by Jane)
Wed 21 Aug, 10:00   [OFFICE]     TMDA permit uploaded (document attached)
                     — Awaiting customs re-assessment —
```

#### UI placement (wireframe)

```
┌─────────────────────────────────────────────────────────────────┐
│ ← Clearance files          CF-2025-0042  [Assigned]             │
│ ABC Imports                                                     │
│ [Transfer] [Update status] [Open in TANESW] [Update customs ▼] │
├─────────────────────────────────────────────────────────────────┤
│ Details │ Workflow │ Expenses │ Documents │ ★ Cargo Timeline   │  ← new tab
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ● Today 2:30 PM   CUSTOMS                                      │
│    Release order issued — cargo cleared                         │
│    Source: Manual (Jane Doe)                                    │
│                                                                 │
│  ● Today 11:00 AM  CUSTOMS                                      │
│    Duty payment confirmed — TZS 4,200,000                       │
│    Source: TRA email (AI parsed, confirmed by Jane)             │
│                                                                 │
│  ● Yesterday       CUSTOMS                                      │
│    Customs query — missing TMDA import permit                   │
│    Source: Manual (Jane Doe)                                    │
│                                                                 │
│  ● Mon 19 Aug      CUSTOMS                                      │
│    TANSAD lodged: TSD-2025-00891                                │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

#### Acceptance criteria

- [ ] Timeline shows internal + customs events in single chronological feed
- [ ] Each event shows: timestamp, category badge (OFFICE/CUSTOMS/PORT/TRANSPORT), plain label, source, actor
- [ ] Empty state explains: "No customs updates yet — mark status after checking TANESW"
- [ ] Timeline accessible to all tenant members with clearance read access (not only Declaration)

---

### 4B. Manual NTANCIS Status Sync

#### What it is

A quick action for **declaration staff** to record what they saw in TANESW — without writing free-text notes that get lost.

#### Step-by-step user flow

1. Jane opens clearance file **CF-2025-0042** in Shehena
2. She clicks **"Open in TANESW"**
   - Browser opens `https://tanesw.tra.go.tz` (or current TRA portal URL)
   - PAD and/or TANSAD copied to clipboard with toast: *"PAD-2025-00456 copied — paste in TANESW search"*
3. Jane logs into TANESW (her own credentials, on her machine — **never stored in Shehena**)
4. She sees status: *"Declaration queried — missing TMDA permit"*
5. Back in Shehena, Jane clicks **"Update customs status"**
6. Modal shows milestone picker + optional notes:

```
┌──────────────── Update customs status ─────────────────┐
│                                                        │
│  Current customs status: Declaration submitted       │
│                                                        │
│  New status:                                           │
│  ○ Declaration submitted                               │
│  ● Customs query raised          ← selected            │
│  ○ Duty assessed                                       │
│  ○ Duty paid                                           │
│  ○ Released                                            │
│  ○ Cancelled / rejected                                │
│                                                        │
│  Notes (optional):                                     │
│  ┌──────────────────────────────────────────────────┐  │
│  │ Missing TMDA import permit                       │  │
│  └──────────────────────────────────────────────────┘  │
│                                                        │
│              [Cancel]  [Save to timeline]              │
└────────────────────────────────────────────────────────┘
```

7. Jane saves → `CustomsStatusEvent` created → appears on Unified Timeline
8. Command Center (Phase 1b) can alert: *"CF-2025-0042 — customs query unanswered 24h"*

#### What AI does

**Nothing.** This is intentionally manual — fast, safe, no TRA credentials on our servers.

#### Default NTANCIS milestone catalog (seed data)

Tenant-configurable via `CustomsStatusCatalog`. Default seed for Tanzania import:

| Code | Plain label | Typical TRA meaning |
|------|-------------|---------------------|
| `PAD_REGISTERED` | PAD registered | Pre-Arrival Declaration accepted |
| `DECLARATION_SUBMITTED` | Declaration submitted to NTANCIS | TANSAD lodged |
| `UNDER_REVIEW` | Under customs review | Awaiting officer processing |
| `IQS_QUERY` | Customs query raised | Integrated Query System — missing docs/info |
| `QUERY_RESPONDED` | Query response submitted | Agent responded to IQS |
| `DUTY_ASSESSED` | Duty assessed | Assessment notice issued |
| `DUTY_PAID` | Duty payment confirmed | Payment received |
| `RELEASED` | Release order issued | Cargo cleared for exit |
| `CANCELLED` | Declaration cancelled | Withdrawn or rejected |
| `EXAMINATION_ORDERED` | Physical examination ordered | Customs inspection required |
| `BOND_REQUIRED` | Bond required | Additional bond before release |

#### Acceptance criteria

- [ ] "Open in TANESW" button on clearance file detail (visible when PAD or TANSAD exists)
- [ ] "Update customs status" action restricted to Declaration staff / HOD / owner (align with `update_declaration_references` permissions)
- [ ] Status picker uses tenant catalog; saves immutable `CustomsStatusEvent`
- [ ] Optional notes field stored on event
- [ ] Command Center surfaces files with stale customs status (configurable threshold, default 24h)

---

### 4C. AI TRA Notification Parser

#### What it is

When TRA sends **SMS or email** about a declaration, AI reads it and **suggests** a timeline update. Staff always confirm before it writes.

#### Why this path

- NTANCIS already notifies agents via SMS/email for many milestones
- No TRA API or credentials required for v1
- Reduces typing — Jane forwards/pastes instead of opening two systems

#### Input channels (v1)

| Channel | How it works |
|---------|--------------|
| **Paste SMS** | Text box on clearance file or global "Customs inbox" page |
| **Forward email** | Tenant forwards to `{tenant-schema}@notify.shehena.<domain>` |
| **Future v2** | Dedicated SMS shortcode or email parsing webhook |

#### Example: TRA SMS

**Input (raw SMS):**
```
TANCIS: TSD-2025-00891 for PAD-2025-00456 has been ASSESSED.
Duty payable TZS 4,200,000. Pay before 25/08/2026.
```

**AI extraction (structured):**
```json
{
  "tansad": "TSD-2025-00891",
  "pad": "PAD-2025-00456",
  "milestone_code": "DUTY_ASSESSED",
  "plain_label": "Duty assessed — TZS 4,200,000 due by 25 Aug 2026",
  "amount": "4200000",
  "currency": "TZS",
  "deadline": "2026-08-25",
  "confidence": 0.94
}
```

**File matching:**
- Primary: exact match on `file_reference_tansad` or `file_reference_pad`
- Secondary: fuzzy match on BL/container if refs missing
- If no match → **Unmatched Inbox** for manual linking

**Staff review UI:**
```
┌──────────────── AI suggested customs update ────────────────┐
│                                                             │
│  Match: CF-2025-0042 — ABC Imports (confidence: 94%)        │
│  PAD: PAD-2025-00456  |  TANSAD: TSD-2025-00891             │
│                                                             │
│  Suggested status: Duty assessed                            │
│  Amount: TZS 4,200,000  |  Due: 25 Aug 2026                 │
│                                                             │
│  Original message:                                          │
│  ┌───────────────────────────────────────────────────────┐  │
│  │ TANCIS: TSD-2025-00891 for PAD-2025-00456 has been... │  │
│  └───────────────────────────────────────────────────────┘  │
│                                                             │
│  Link to different file: [Search clearance files ▼]         │
│                                                             │
│         [Reject]              [Confirm & add to timeline]   │
└─────────────────────────────────────────────────────────────┘
```

#### What AI does vs what it does NOT do

| AI does | AI does NOT do |
|---------|----------------|
| Parse SMS/email text | Log into TANESW |
| Extract PAD, TANSAD, status, amounts, dates | Auto-write to timeline without confirmation |
| Match to clearance file | Guess file link if confidence < threshold (e.g. 80%) |
| Suggest milestone from catalog | Submit declarations to TRA |
| Store raw payload for audit | Store TRA passwords |

#### Confidence & safety rules

- **≥ 90% match confidence + ≥ 85% parse confidence** → show as high-confidence suggestion
- **Below threshold** → route to Unmatched Inbox; staff must pick file manually
- All suggestions expire after 7 days if not acted on
- Full audit: raw text, parsed JSON, model version, confirming user, timestamp

#### Side effects on confirm

1. Create `CustomsStatusEvent` (source: `sms_parse` or `email_parse`)
2. Append to Unified Timeline
3. Notify finance if `DUTY_ASSESSED` (Command Center / in-app notification)
4. Optional: trigger client status email (Enterprise tier)

#### Acceptance criteria

- [ ] Paste-SMS UI on clearance detail + global customs inbox page
- [ ] Email ingestion endpoint (tenant-scoped inbound address)
- [ ] Celery job: parse → match → create `CustomsNotificationIngest` (status: pending_review)
- [ ] Review UI with Confirm / Reject / Re-link
- [ ] Unmatched inbox for failed matches
- [ ] Entitlement gate: `integrations.customs_visibility`

---

## 5. Data model specification

Extend `apps/clearance` (preferred over new app — keeps customs domain together).

### New models

```python
# CustomsStatusCatalog — tenant-scoped NTANCIS milestone definitions
# Fields: code, plain_label, description, sort_order, is_terminal, status

# CustomsStatusEvent — immutable customs milestone (append-only)
# Fields: file FK, catalog FK, plain_label (snapshot), notes, occurred_at,
#         source (manual|sms_parse|email_parse|api|port_feed),
#         raw_payload JSON, synced_by FK, confirmed_at

# CustomsNotificationIngest — raw notification + AI parse result
# Fields: raw_text, channel (sms|email), parsed_json, match_file FK nullable,
#         match_confidence, parse_confidence, review_status (pending|confirmed|rejected|expired),
#         reviewed_by FK, suggested_event FK nullable

# CargoTrackingLink — optional cross-module links (future v2)
# Fields: clearance_file FK, trip FK nullable, inbond_file FK nullable,
#         linked_at, linked_by
```

### Relationship to existing models

| Existing | Relationship |
|----------|--------------|
| `ClearanceFile.file_reference_pad` | Matching key for AI parser + TANESW deep link |
| `ClearanceFile.file_reference_tansad` | Matching key for AI parser + TANESW deep link |
| `ClearanceOperationalStatusEvent` | Stays separate — office milestones, not customs system milestones |
| `ClearanceStatusEvent` | Stays separate — internal workflow stage moves |
| `Document` | Permit uploads after IQS query appear on timeline as office events |

### API endpoints (sketch)

```
GET    /api/v1/clearance-files/{id}/cargo-timeline/
POST   /api/v1/clearance-files/{id}/customs-status/
POST   /api/v1/customs-notifications/parse/          # paste SMS
GET    /api/v1/customs-notifications/inbox/          # pending + unmatched
POST   /api/v1/customs-notifications/{id}/confirm/
POST   /api/v1/customs-notifications/{id}/reject/
GET    /api/v1/customs-status-catalog/
```

---

## 6. Future-proof evolution path

Design so each phase **adds a data source**, not a rewrite.

```mermaid
flowchart TB
    subgraph v1 [Phase 1c — Now]
        Manual[Manual status sync]
        Parser[AI SMS email parser]
        Timeline[Unified Timeline]
    end

    subgraph v2 [Phase 2 — 6-12 months]
        ClientPortal[Client status portal]
        PortManual[Port gate-out manual]
        TripLink[Trip bond linking]
        WhatsApp[WhatsApp status digest]
    end

    subgraph v3 [Phase 3 — 12-18 months]
        ClientConnector[Desktop browser connector]
        TPAFeed[TPA port feed if API available]
    end

    subgraph v4 [Phase 4 — partnership dependent]
        TRAAPI[Official TRA read API]
        Webhooks[TRA webhooks]
    end

    Manual --> Timeline
    Parser --> Timeline
    Timeline --> ClientPortal
    Timeline --> WhatsApp
    TripLink --> Timeline
    PortManual --> Timeline
    ClientConnector --> Timeline
    TPAFeed --> Timeline
    TRAAPI --> Timeline
    Webhooks --> Timeline
```

| Version | Data sources | User effort | TRA credentials in Shehena |
|---------|--------------|-------------|---------------------------|
| **v1** | Manual + AI parser | Medium | Never |
| **v2** | + client portal, trip/bond links, WhatsApp | Low | Never |
| **v3** | + client-side connector (credentials on user machine) | Low | Never on server |
| **v4** | + official TRA API/webhooks | Minimal | OAuth/API key per tenant (official) |

**Key design rule:** All sources write to the same `CustomsStatusEvent` table with a `source` field. UI and Command Center never care where the event came from.

---

## 7. Full AI & intelligence roadmap

### Phase 0 — Foundation (2–3 weeks)

- `apps/intelligence` Django app
- LLM gateway (provider abstraction, audit logging, rate limits)
- pgvector setup for tenant-scoped RAG
- Entitlement seeds
- Shared `AiJob` / `AiSuggestion` models (human-in-the-loop pattern)

### Phase 1 — Demo killers (4–6 weeks)

| Feature | Doc section |
|---------|-------------|
| Customs Cargo Visibility v1 (4A + 4B + 4C) | Section 4 above |
| Smart Document Ingestion | Plan Tier 1 #1 |
| Command Center v1 | Plan Tier 1 #3 |

### Phase 2 — Daily driver (6–8 weeks)

- Shehena Copilot (tenant RAG)
- Letter drafting from clearance/bond context
- Customs v2: client status portal, trip/bond timeline linking

### Phase 3 — Margin protection (8–12 weeks)

- Smart Quotation / Margin Guard
- Fuel Integrity Monitor
- Customs: WhatsApp digest of cargo status for clients

### Phase 4 — Predictive ops (12–16 weeks)

- Clearance SLA & delay prediction (uses customs event durations)
- Intelligent Job Orchestration
- Cash request anomaly detection

### Phase 5 — Official integrations (ongoing)

- TRA partnership outreach (`services@tra.go.tz`, `huduma@tra.go.tz`)
- AEO program alignment for tenant CFAs
- Swap parser backend for official feed when available

### Future horizon (18+ months)

| Feature | Notes |
|---------|-------|
| Zambia ASYCUDA integration | When expanding beyond Tanzania |
| TPA Terminal Operating System feed | Port container gate-in/gate-out |
| eCTS waiver tracking | For AEO tenants |
| Cross-tenant anonymized benchmarks | Only with explicit consent + aggregation |
| Voice note → customs update | Swahili/English transcription for field staff |

---

## 8. Complete feature catalog (all tiers)

### Tier 1 — Ship first

1. Smart Document Ingestion (OCR → auto-fill clearance fields)
2. Shehena Copilot (domain Q&A + action suggestions)
3. Proactive Command Center (prioritized alerts)
4. **Customs Cargo Visibility** (timeline + manual sync + TRA parser)

### Tier 2 — Deep moat

5. Clearance SLA & delay prediction
6. Intelligent Job Orchestration ("similar jobs")
7. Smart Quotation & Margin Guard
8. Fuel Integrity Monitor

### Tier 3 — Expansion

9. Client 360 Intelligence
10. Cash Request Anomaly Detection
11. WhatsApp / SMS Operations Digest

### Tier 4 — Customs & visibility expansion

12. Client-facing cargo status portal (read-only link for importers)
13. Port milestone tracking (manual → TPA API)
14. End-to-end cargo graph (clearance → bond → trip on one timeline)
15. Official TRA/TANESW API integration
16. Client-side TANESW connector (browser extension)

---

## 9. AI responsibility matrix (global rule)

Every AI feature on Shehena follows this pattern:

```
Input → AI suggests → Human confirms → System writes → Audit log
```

| Feature | AI suggests | Human must confirm | Auto-action allowed |
|---------|-------------|-------------------|---------------------|
| Document extraction | Field values | Yes, per field or batch | None |
| TRA notification parse | Customs milestone + file link | Yes | None |
| Copilot | Answers, drafts | Before sending letters | None |
| Command Center | Priority + explanation | No (read-only feed) | Notifications only |
| Margin guard | Warning on save | Yes (can override with reason) | Block save optional |
| SLA prediction | Risk score | No (read-only) | Alerts only |

**Never auto-action:** money movement, customs submissions, status writes to TRA, payroll, bond release.

---

## 10. Monetization (entitlements)

| Entitlement code | Feature | Suggested tier |
|------------------|---------|----------------|
| `ai.document_intelligence` | OCR extraction | Growth+ |
| `ai.copilot` | Domain assistant | Growth+ |
| `ai.command_center` | Prioritized feed | Growth+ |
| `integrations.customs_visibility` | Timeline + manual sync + TRA parser | Enterprise |
| `integrations.client_cargo_portal` | Client read-only status links | Enterprise |
| `ai.predictions` | SLA/margin/fuel models | Enterprise |

---

## 11. Success metrics

| Feature | Metric |
|---------|--------|
| Unified Timeline | % clearance files with ≥1 customs event; avg events per file |
| Manual sync | Time from TANESW check to Shehena update |
| TRA parser | Parse accuracy; % confirmed vs rejected; % auto-matched |
| Overall | Reduction in "status check" phone calls; client portal views |
| Business | Enterprise tier attach rate; demo conversion lift |

---

## 12. What we explicitly will NOT build

- Server-side login/scraping of `tanesw.tra.go.tz`
- Storing TRA passwords in Shehena database
- GPS cargo tracking (no telematics)
- Fully autonomous customs submissions
- Generic AI image/video generators
- Cross-tenant data sharing without consent

---

## 13. Open questions (resolve before Phase 1c implementation)

1. **Inbound email domain** — `notify.shehena.kezmak.co.tz` vs per-tenant subdomain?
2. **TRA SMS sender IDs** — collect real samples from Kezmak/Thosmamis for parser tuning
3. **Permission model** — extend Declaration-only gate or allow Operations to view (not edit) customs timeline?
4. **Client portal** — Phase 1c or defer to Phase 2?
5. **Swahili parser** — TRA messages may mix Swahili/English; confirm LLM prompt strategy

---

## 14. Implementation file map (when execution starts)

| Area | Path |
|------|------|
| Strategy doc (this file) | `docs/ai-intelligence-strategy.md` |
| Clearance models | `apps/clearance/models/` |
| Clearance views | `apps/clearance/views/clearance_files.py` |
| Intelligence app | `apps/intelligence/` (new) |
| Clearance detail UI | `Frontend/.../clearance/[id]/page.tsx` |
| New UI components | `Frontend/.../components/clearance/CargoTimeline.tsx` (new) |
| Entitlements | `apps/billing/management/commands/seed_plans.py` |

---

*This document should be updated whenever strategy changes. Implementation checkboxes live in the phase plan and module PRs.*

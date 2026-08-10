# Module 2: Directory (Clients) — PRD

**Status:** 🟡 Partial — Phase A (model depth) complete; Phase B (Client 360 endpoint) not started, deliberately blocked
**Last verified against live code:** 2026-08-10, re-verification pass (models + views + serializers + service layer read directly in both repos); Phase A implemented same day

## 1. Why this module matters

Every clearance file, transportation trip, invoice, and bond file in the system is billed to a `Client`. Freightbase's current `Client` is a clean, working 7-field record — but it's thin enough that several downstream modules (Fleet's trip-client workflows, Bond's warehouse preference, Operations' clearance-client licensing) will have nowhere to read the fields they need once they're built. This module exists to bring `Client` to field parity with Thosmamis before those modules start depending on it, and — once they exist — to add the Client 360 aggregation view Thosmamis account managers use daily.

Unlike Module 1 and Module 8, this module is not on the platform's critical financial path. It's a straightforward, low-risk port for Phase A. Phase B is a genuine cross-module aggregation feature that cannot be built correctly until its data sources exist.

## 2. Scope

**In scope for this round of work (Phase A only):**
- Extend `Client` with the business-identity, transportation-contact, clearance-specific, and address fields Thosmamis has
- Add `ClientPersonnel` (named contacts per client, with service-role flags)
- Indexes matching query patterns (name search, service-type filtering)
- Full CRUD test coverage including cross-tenant isolation

**Explicitly out of scope for this round (tracked, not forgotten):**
- **Client 360 / overview endpoint (Phase B)** — aggregates clearance files (Module 3), transportation trips (Module 4), invoices (Module 5/Finance), and bond files (Module 7). Confirmed via `README.md`'s master tracker as of 2026-08-10: Module 3 is 🟡 Partial, Module 4 is 🟡 Partial/thin, Module 5 is 🔴 **not started at all** (no `apps.finance` exists yet), Module 7 is 🟢 near-complete. Three of the four data sources are missing or too thin to aggregate from meaningfully — building Phase B now would mean either omitting most of the view's value or inventing placeholder data. Per the master build order (`gap-closure-module-workflow` skill), Phase B is picked up once Modules 3, 4, and 5 have enough depth, not on any fixed date.
- Changing `service_type` from Freightbase's single choice field to Thosmamis's two independent booleans (`clearance_client`/`transportation_client`) — the flat file's own recommendation was to keep Freightbase's simpler approach unless a real tenant hits the limitation; re-confirmed during this pass, no reason found to reverse that.

## 3. User stories

- As an operations user, I need to record a client's business registration, import license, and preferred bonded warehouse, so that clearance files reference real client licensing data instead of leaving it blank.
- As a transportation coordinator, I need a client's preferred payment terms, cargo types, and logistics contact, so that a new trip for that client can be quoted and staffed correctly without asking the client again.
- As any tenant member, I need to record multiple named contacts per client (with roles like "primary", "clearance contact", "payment contact"), so that the right person is reached for the right kind of question.
- (Phase B, deferred) As an MD/Finance/HOD, I need a single view of a client's files, trips, invoices, and bond files with a currency-broken-out financial summary, so that I can assess a client relationship without navigating four separate modules.

## 4. Acceptance criteria

- [x] A client record captures everything a Thosmamis clearance or transport file references today (no missing field forces a workaround elsewhere). (Phase A)
- [x] Client personnel can be added/edited/removed against a client, with service-role flags and a primary-contact designation. (Phase A)
- [x] Cross-tenant isolation holds for both `Client` and `ClientPersonnel` (structural, not just filtered — same schema-per-tenant guarantee already relied on elsewhere). (Phase A)
- [ ] (Phase B, deferred) A client's 360 view returns correct, currency-separated financial totals and correctly paginated sub-lists, matching Thosmamis's output on a parallel test case.

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 (role layer) | Phase B's `CanViewClient360`-equivalent permission needs MD/Finance/HOD archetype checks | Met — `apps.core.permissions.IsOwnerOrHOD`/`IsFinance`/`IsHeadOfFinance` exist and are reusable as-is |

| Blocks | Why |
|---|---|
| Module 4 (Fleet/Transportation) | Trip-client workflows read `preferred_cargo_types`, `preferred_payment_terms`, `logistics_contact_*` once they exist |
| Client 360 (this module, Phase B) | Cannot be built until Modules 3, 4, 5 have depth — self-referential, tracked here not as an external block |

## 6. Success metrics

- Zero fields that a later module has to bolt onto `Client` ad hoc because this pass missed them.
- `ClientPersonnel` cross-tenant isolation covered by a test in the same style as `BranchAuthorization`/`DepartmentAssignment` (two tenants, same-looking data, structural proof of separation).

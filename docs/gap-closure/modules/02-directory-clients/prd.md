# Module 2: Directory (Clients) — PRD

**Status:** 🟢 Feature-complete for documented scope — Phases A (model depth) and B (Client 360 endpoint) both done
**Last verified against live code:** 2026-08-10 (Phase A), 2026-08-11 (Phase B, re-verified once Modules 3/4/5 reached the depth Phase B needed)

## 1. Why this module matters

Every clearance file, transportation trip, invoice, and bond file in the system is billed to a `Client`. Freightbase's current `Client` is a clean, working 7-field record — but it's thin enough that several downstream modules (Fleet's trip-client workflows, Bond's warehouse preference, Operations' clearance-client licensing) will have nowhere to read the fields they need once they're built. This module exists to bring `Client` to field parity with Thosmamis before those modules start depending on it, and — once they exist — to add the Client 360 aggregation view Thosmamis account managers use daily.

Unlike Module 1 and Module 8, this module is not on the platform's critical financial path. It's a straightforward, low-risk port for Phase A. Phase B is a genuine cross-module aggregation feature that cannot be built correctly until its data sources exist.

## 2. Scope

**In scope for this round of work (Phase A only):**
- Extend `Client` with the business-identity, transportation-contact, clearance-specific, and address fields Thosmamis has
- Add `ClientPersonnel` (named contacts per client, with service-role flags)
- Indexes matching query patterns (name search, service-type filtering)
- Full CRUD test coverage including cross-tenant isolation

**Phase B (done, 2026-08-11) — Client 360 / overview endpoint:** aggregates clearance files (Module 3), transportation trips (Module 4), invoices (Module 5/Finance), and bond files (Module 7) — built once all four sources reached sufficient depth (Modules 3/4/5 all reached 🟢 feature-complete this session; Module 7 was already ready). See `rules.md` for the real field-name differences found versus the original 2026-08-10 design notes.

**Still out of scope (tracked, not forgotten):**
- Changing `service_type` from Freightbase's single choice field to Thosmamis's two independent booleans (`clearance_client`/`transportation_client`) — the flat file's own recommendation was to keep Freightbase's simpler approach unless a real tenant hits the limitation; re-confirmed during this pass, no reason found to reverse that.

## 3. User stories

- As an operations user, I need to record a client's business registration, import license, and preferred bonded warehouse, so that clearance files reference real client licensing data instead of leaving it blank.
- As a transportation coordinator, I need a client's preferred payment terms, cargo types, and logistics contact, so that a new trip for that client can be quoted and staffed correctly without asking the client again.
- As any tenant member, I need to record multiple named contacts per client (with roles like "primary", "clearance contact", "payment contact"), so that the right person is reached for the right kind of question.
- As an Owner/Admin/HOD/Finance user, I need a single view of a client's files, trips, invoices, and bond files with a currency-broken-out financial summary, so that I can assess a client relationship without navigating four separate modules. (Phase B)

## 4. Acceptance criteria

- [x] A client record captures everything a Thosmamis clearance or transport file references today (no missing field forces a workaround elsewhere). (Phase A)
- [x] Client personnel can be added/edited/removed against a client, with service-role flags and a primary-contact designation. (Phase A)
- [x] Cross-tenant isolation holds for both `Client` and `ClientPersonnel` (structural, not just filtered — same schema-per-tenant guarantee already relied on elsewhere). (Phase A)
- [x] A client's 360 view returns correct, currency-separated financial totals and correctly paginated sub-lists. (Phase B)

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 (role layer) | Phase B's `CanViewClient360` permission needs Owner/HOD/Finance archetype checks | Met — `apps.core.permissions.IsOwnerOrHOD`/`IsFinance` exist and are reused as-is |
| Module 3 (Operations/Clearance) | Phase B aggregates clearance files | Met — 🟢 feature-complete |
| Module 4 (Fleet/Transportation) | Phase B aggregates transportation trips | Met — 🟢 feature-complete |
| Module 5 (Finance/Payroll) | Phase B aggregates invoices | Met — 🟢 feature-complete |
| Module 7 (Bond) | Phase B aggregates bond files | Met — already ready |

| Blocks | Why |
|---|---|
| Module 4 (Fleet/Transportation) | Trip-client workflows read `preferred_cargo_types`, `preferred_payment_terms`, `logistics_contact_*` once they exist |
| Module 1 Phase E | Its "client overview endpoint — decide ownership" item depended on this module's Phase B existing first; now unblocked |

## 6. Success metrics

- Zero fields that a later module has to bolt onto `Client` ad hoc because this pass missed them.
- `ClientPersonnel` cross-tenant isolation covered by a test in the same style as `BranchAuthorization`/`DepartmentAssignment` (two tenants, same-looking data, structural proof of separation).

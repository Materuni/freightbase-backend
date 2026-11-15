# Freightbase Gap-Closure Program

**Purpose.** Freightbase is a copy of Thosmamis — the proven system already running Thosma Logistics (Thosma is the client; Freightbase/Shehena is Muniko's own independent venture, not Kezmak's) — rebuilt with multi-tenant architecture (schema-per-tenant, subdomain routing, plan/billing) so it can be sold to more than one client. The tenant-architecture wrapper is already correct and largely built. What's missing is the business logic *inside* it: module by module, Freightbase needs to reach functional parity with Thosmamis.

This folder is the working plan for two backend developers to close that gap in a structured, trackable way.

**AI & intelligence strategy (future features):** [ai-intelligence-strategy.md](ai-intelligence-strategy.md) — customs cargo visibility, AI roadmap, NTANCIS integration path.

Every module gets its own document set with: what Thosmamis has (the spec), what Freightbase currently has, a concrete gap list, tenant-configuration decisions, a phased implementation checklist, and acceptance criteria. Check items off as you go — these docs are the source of truth for progress, not a side artifact.

**Workflow rules live in `RULES.md` — read it before starting any module.** It covers the mandatory pre-implementation re-verification pass, the six required files per module, the phase-completion gate (tests + data-flow documentation), and the master-status update protocol. This isn't optional process overhead — Module 8's near-complete tracker status hid the fact that its actual core function didn't exist; `RULES.md` exists specifically to stop that from happening again.

**Ready-to-run Claude Code prompts live in `prompts/`.** Each one is a self-contained assignment — one per module phase — that runs the full `RULES.md` workflow unattended against a real Docker/Postgres environment: re-verify, implement, run the real test suite and fix failures, document data flow, update the tracker, commit locally. See `prompts/README.md` for setup and sequencing. They never push or open a PR — that step is always left to a human.

Reference material: `Thosmamis_to_Freightbase_Analysis.docx` and `Freightbase_Parity_Gap_Report.docx` in the project root are the narrative reports this plan was built from. This folder is the actionable, per-module breakdown of the same findings.

**Verification note.** Every module doc has been through two passes: an initial models-only comparison, then a full second pass reading the actual `views/`, `serializers/`, `services/`, and `signals`/`consumers` code in both codebases (not just model field diffs) and correcting each doc against what's really implemented. Where a doc's finding changed between passes, it says so explicitly (e.g. Module 10/Notifications' real-time-transport recommendation, Module 13/Inventory's tire-exchange deprecation finding). Business logic in Django often lives in the view/service layer, not the model — several of the largest gaps in this plan (Module 4's entire trip lifecycle state machine, Module 3's status-update authorization, Module 8's multi-level approval) were invisible from models alone and only surfaced in the second pass.

## Key cross-module findings from the deep audit

A few things surfaced that don't belong to any single module and are worth reading before picking a task:

- **A role-permission layer is the universal blocker.** Nearly every Thosmamis approval/authorization check depends on role-driven permission classes (`IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager`, and others) that don't exist in Freightbase yet — only tenant-level `IsTenantMember`/`HasEntitlement`. Module 1 Phase A designs this. Do it first; Modules 3, 4, 5, 6, and 8 all have P0 items that depend on it.
- **Three modules share one missing feature, not three.** Trip fuel-checkpoint planning is split across Module 4 (Fleet/Trips) and Module 6 (Fuel) in Thosmamis's own code, and tire-inventory-to-fuel-provider settlement connects Module 6 and Module 13. Build these once, referenced from both docs — don't let two developers each build half of the same feature independently.
- **Two confirmed P0 authorization/business-rule gaps, not just missing fields:** Module 3's clearance status updates and Module 8's cash request approval are both currently callable by any tenant member with no role or ownership check — this is a live authorization gap in the current Freightbase code, not a hypothetical one.
- **Not everything in Thosmamis should be ported as-is** — Module 13 found `TireExchange` explicitly marked deprecated in Thosmamis's own code in favor of a newer path. Read a feature's actual current usage/status before assuming "port it" is the right instruction, especially for older-looking modules.
- **Cash Management (Module 8) is not a peer module — it's the platform's funding chokepoint, and it's currently non-functional at the one thing that matters most.** Every office expense, clearance-file expense, and trip/vehicle expense in the business becomes a `CashRequest` before money moves; Thosmamis's payment flow re-validates the paying branch's balance and debits it atomically. Freightbase's equivalent (`record_payment()`) just increments a counter — no branch link, no balance check, no debit, because Module 1's Branch doesn't exist yet either. Module 8's tracker status ("near-complete") reflects CRUD/approval-shell completeness only; its actual core function is unbuilt. **Build Module 1 (Branch) and Module 8's fund-validation piece together, not in separate phases** — see the revised phasing below.
- **App structure correction (2026-08-10): `apps.operations` was a Freightbase-only merge of two separate Thosmamis domains, undocumented, and has been split.** Module 4's `Trip`/`TruckAssignment` and Module 3's `ClearanceFile`/`ClearanceWorkflow` had both been living inside one `apps.operations` app since Module 4 Phase A's first commit. Thosmamis keeps transportation as a genuinely separate top-level app; nothing in this repo ever explained why Freightbase didn't. Found when the user went looking for "the transportation app" and there wasn't one. Split into real `apps.transportation` and `apps.clearance` apps (pure relocation — no model/business-logic changes, 160/160 tests passing before and after). `apps.fleet` (`Vehicle`, `Driver`) was deliberately left as its own app, unaffected — that split from transportation was already a confirmed, correct Freightbase improvement over Thosmamis, not part of this problem. See both modules' `memory.md` for the full account.

---

## Document structure: two formats, by design

Modules **1 (Accounts & Branches)** and **8 (Cash Management)** have been converted to the full six-file structure — `prd.md`, `architecture.md`, `design.md`, `phases.md`, `rules.md`, `memory.md` — in their own `modules/<module-name>/` folder. They're the two worked examples: Module 1 because everything else is blocked on it, Module 8 because it's the funding chokepoint and the module where a models-only read most badly misjudged real status.

The remaining 11 modules are still single flat files (`modules/NN-name.md`), each containing the equivalent content in a more condensed form. **This is intentional, not a backlog** — per `RULES.md`, a module gets scaffolded into the full six-file structure just-in-time, when a developer is actually about to start implementation on it, not speculatively ahead of time. The gap-closure Skill (see bottom of this doc) automates that scaffolding step, seeding the six files from `_templates/` and the flat file's existing content, then walking the pre-implementation re-verification pass before any code is written.

Don't start writing implementation code against a flat-file module without first running that scaffold-and-verify step — the flat files were last verified 2026-08-09 and may have drifted from live code by the time you pick them up.

## How to use this folder

1. Pick a module from the tracker below (respect the suggested phase order — closest-to-parity modules first, to validate the "port a Thosmamis module into a tenant app" pattern before the big lifts).
2. If it's Module 1 or 8, open its folder in `modules/<module-name>/` and start with `phases.md`. If it's any other module, scaffold it into the six-file structure first (via the Skill, or manually using `_templates/` — see `RULES.md` §2) before writing code.
3. Before touching code, run the pre-implementation re-verification pass in `RULES.md` §1 — even for Module 1/8, don't assume the doc is still accurate if time has passed since its last-verified date.
4. Create a branch: `git checkout -b module/<module-name>/<short-task>` (e.g. `module/finance/salary-model`).
5. Work through `phases.md` top to bottom — models → migrations → serializers → views/permissions → seed data → tests → docs. Don't skip tests; see `cross-cutting/01-testing-quality.md` and `RULES.md` §5 — testing is the single highest-risk gap in the whole codebase right now.
6. At the end of each phase, clear the phase-completion gate in `RULES.md` §3: all checkboxes checked, full test suite passing (not just new tests), every new/changed data path documented per the `RULES.md` §4 template, module status line and this README's tracker updated in the same PR, and a dated entry added to `memory.md`.
7. Open a PR against `main` referencing the module doc section you completed. Tag the other developer as reviewer if the change touches shared code (`apps.core`, `apps.accounts`, `apps.billing`, tenant middleware/permissions).
8. Two people, one repo: claim a module by writing your name in the "Owner" column below before starting, so you don't duplicate work. Update it when done or if you hand it off.

**Branch/PR conventions**
- Branch: `module/<module>/<task-slug>`
- Commit messages: `<module>: <what changed>` (matches the existing repo's log style, e.g. `Add Bond management — customs bonded-warehouse cargo tracking`)
- Every PR that adds a model touches: model → migration → serializer → view/urls → admin registration (if useful) → test → module doc checkbox updated

**Folder reference**
- `RULES.md` — the master workflow rulebook (re-verification protocol, required files, phase gate, data-flow template, testing requirements, status-update protocol)
- `_templates/` — the six blank per-module file templates, used to scaffold a flat-file module into the full structure
- `modules/01-accounts-branches/`, `modules/08-cash-management/` — the two worked examples, fully built out
- `modules/NN-name.md` — the remaining 11 modules, condensed single-file format pending just-in-time scaffolding
- `cross-cutting/` — workstreams that aren't tied to one module (testing, payments/billing, observability)

---

## Master tracker

| # | Module | Status | Owner | Doc |
|---|---|---|---|---|
| 1 | Accounts & Branches | 🟢 Feature-complete for documented scope — Phases A–E (role layer, Branch model, transaction ledger, org structure/fuller auth, leave requests) all done | _unassigned_ | [modules/01-accounts-branches/](modules/01-accounts-branches/phases.md) |
| 2 | Directory (Clients) | 🟢 Feature-complete for documented scope — Phase A (model depth) and Phase B (Client 360, now that Modules 3/4/5 have depth) both done | _unassigned_ | [modules/02-directory-clients/](modules/02-directory-clients/phases.md) |
| 3 | Operations (Clearance) | 🟢 Feature-complete for documented scope — Phases A–D all done. `submit`/`transfer` re-verified as real in Thosmamis but deliberately not built (same reason as the standing "no `FileTransfer`" decision) — see the module's `rules.md`, not a gap | _unassigned_ | [modules/03-operations-clearance/](modules/03-operations-clearance/phases.md) |
| 4 | Fleet (Transportation) | 🟢 Feature-complete for documented scope — Phases A (trip lifecycle), B (vehicle compliance), C (driver license depth), and D (trip financials & contracts) all done | _unassigned_ | [modules/04-fleet-transportation/](modules/04-fleet-transportation/phases.md) |
| 5 | Finance (Payroll) | 🟢 Feature-complete for documented scope — Phases A–D (salary lifecycle, loans/fines/advances, self-service, PayrollProfile + projected EOM + PDF + bank TXT) all done | _unassigned_ | [modules/05-finance-payroll/](modules/05-finance-payroll/phases.md) |
| 6 | Fuel Management | 🟢 Feature-complete for documented scope — Phases A (fuel order lifecycle), B (provider financial accounts, cash + credit only — tire-barter deferred to Module 13), C (truck fuel ledger), and D (price snapshots, office assets, structured checkpoints, trip-lifecycle fuel hooks) all done | _unassigned_ | [modules/06-fuel-management/](modules/06-fuel-management/phases.md) |
| 7 | Bond | 🟡 Partial — Phases A (invoicing + payment, including a real payment-recording endpoint Thosmamis itself never finished) and B (workflow completions: close/create-exbond/remove-chassis/bulk chassis-status) done; Phase C (automation/dashboards) not started | _unassigned_ | [modules/07-bond/](modules/07-bond/phases.md) |
| 8 | Cash Management | 🟢 Complete — all phases (0, A, B, C) done, all `prd.md` acceptance criteria met | _unassigned_ | [modules/08-cash-management/](modules/08-cash-management/phases.md) |
| 9 | Letters | 🟢 Near-complete | _unassigned_ | [modules/09-letters.md](modules/09-letters.md) |
| 10 | Notifications | 🟡 Partial, weaker | _unassigned_ | [modules/10-notifications.md](modules/10-notifications.md) |
| 11 | Documents | 🟡 Present, thinner | _unassigned_ | [modules/11-documents.md](modules/11-documents.md) |
| 12 | Reports & Analytics | 🟡 Partial | _unassigned_ | [modules/12-reports-analytics.md](modules/12-reports-analytics.md) |
| 13 | Inventory (Tires) | 🔴 Not started | _unassigned_ | [modules/13-inventory.md](modules/13-inventory.md) |

**Status key:** 🟢 Near-complete (parity check only) · 🟡 Partial (core gaps to close) · 🔴 Not started (net-new build)

**Cross-cutting workstreams** (not tied to one module, but block onboarding a second real client regardless of module parity):

| Workstream | Status | Owner | Doc |
|---|---|---|---|
| Testing & quality | 🔴 Critical gap | _unassigned_ | [cross-cutting/01-testing-quality.md](cross-cutting/01-testing-quality.md) |
| Payments & billing hardening | 🔴 Not started | _unassigned_ | [cross-cutting/02-payments-billing.md](cross-cutting/02-payments-billing.md) |
| Observability & ops | 🔴 Not started | _unassigned_ | [cross-cutting/03-observability-ops.md](cross-cutting/03-observability-ops.md) |

---

## Suggested phasing

**Phase 0 — Foundation, including the financial core (do first, not in parallel with anything else that touches money):**
Testing harness for the tenant boundary (`cross-cutting/01`), Module 1's Branch model + ledger, and Module 8's fund-validation piece (branch FK, balance check, atomic debit on payment) — build these two together, since Module 8 cannot do its actual job without Module 1. This is the platform's money-movement core; every other module's expense features (Modules 3, 4, 5) are inert without it. Module 1's role-permission layer (Phase A in that doc) also belongs here — it's a prerequisite for approval logic in Modules 3, 4, 5, 6, and 8.

**Phase 1 — Close the remaining near-complete modules (fast wins, validates the pattern):**
Bond, Letters, and the rest of Cash Management (multi-level approval, bulk payment) once its Phase 0 piece is done. These are closest to parity; finishing them end-to-end (including tests) sets the template every later module should follow.

**Phase 2 — Core operational parity:**
Directory (Clients), Operations (Clearance), Fleet (Transportation), Fuel Management, Notifications, Documents, Reports & Analytics.

**Phase 3 — The two big lifts (scope as their own mini-projects):**
Finance/Payroll and Inventory — both are entire subsystems that don't exist yet, not incremental additions.

**Ongoing:** Payments/billing hardening and observability should land before any second real tenant is onboarded, independent of module phase.

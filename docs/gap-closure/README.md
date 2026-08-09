# Freightbase Gap-Closure Program

**Purpose.** Freightbase is a copy of Thosmamis — the proven system already running Kezmak's first client — rebuilt with multi-tenant architecture (schema-per-tenant, subdomain routing, plan/billing) so it can be sold to more than one client. The tenant-architecture wrapper is already correct and largely built. What's missing is the business logic *inside* it: module by module, Freightbase needs to reach functional parity with Thosmamis.

This folder is the working plan for two backend developers to close that gap in a structured, trackable way. Every module gets its own document with: what Thosmamis has (the spec), what Freightbase currently has, a concrete gap list, tenant-configuration decisions, a phased implementation checklist, and acceptance criteria. Check items off as you go — these docs are the source of truth for progress, not a side artifact.

Reference material: `Thosmamis_to_Freightbase_Analysis.docx` and `Freightbase_Parity_Gap_Report.docx` in the project root are the narrative reports this plan was built from. This folder is the actionable, per-module breakdown of the same findings.

---

## How to use this folder

1. Pick a module from the tracker below (respect the suggested phase order — closest-to-parity modules first, to validate the "port a Thosmamis module into a tenant app" pattern before the big lifts).
2. Open its doc in `modules/`, read the gap list and implementation plan.
3. Create a branch: `git checkout -b module/<module-name>/<short-task>` (e.g. `module/finance/salary-model`).
4. Work through the checklist top to bottom — models → migrations → serializers → views/permissions → seed data → tests → docs. Don't skip tests; see `cross-cutting/01-testing-quality.md` — this is the single highest-risk gap in the whole codebase right now.
5. Check off items **in the module doc itself** as you complete them, and update its status line and the summary table below in the same PR.
6. Open a PR against `main` referencing the module doc section you completed. Tag the other developer as reviewer if the change touches shared code (`apps.core`, `apps.accounts`, `apps.billing`, tenant middleware/permissions).
7. Two people, one repo: claim a module by writing your name in the "Owner" column below before starting, so you don't duplicate work. Update it when done or if you hand it off.

**Branch/PR conventions**
- Branch: `module/<module>/<task-slug>`
- Commit messages: `<module>: <what changed>` (matches the existing repo's log style, e.g. `Add Bond management — customs bonded-warehouse cargo tracking`)
- Every PR that adds a model touches: model → migration → serializer → view/urls → admin registration (if useful) → test → module doc checkbox updated

---

## Master tracker

| # | Module | Status | Owner | Doc |
|---|---|---|---|---|
| 1 | Accounts & Branches | 🟡 Partial | _unassigned_ | [modules/01-accounts-branches.md](modules/01-accounts-branches.md) |
| 2 | Directory (Clients) | 🟡 Partial | _unassigned_ | [modules/02-directory-clients.md](modules/02-directory-clients.md) |
| 3 | Operations (Clearance) | 🟡 Partial | _unassigned_ | [modules/03-operations-clearance.md](modules/03-operations-clearance.md) |
| 4 | Fleet (Transportation) | 🟡 Partial, thin | _unassigned_ | [modules/04-fleet-transportation.md](modules/04-fleet-transportation.md) |
| 5 | Finance (Payroll) | 🔴 Not started | _unassigned_ | [modules/05-finance-payroll.md](modules/05-finance-payroll.md) |
| 6 | Fuel Management | 🟡 Partial | _unassigned_ | [modules/06-fuel-management.md](modules/06-fuel-management.md) |
| 7 | Bond | 🟢 Near-complete | _unassigned_ | [modules/07-bond.md](modules/07-bond.md) |
| 8 | Cash Management | 🟢 Near-complete | _unassigned_ | [modules/08-cash-management.md](modules/08-cash-management.md) |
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

**Phase 0 — Foundation (do first, in parallel with Phase 1):**
Testing harness for the tenant boundary (`cross-cutting/01`), and closing the Branch/Department gap in Accounts (`modules/01`) — almost every other module depends on branches existing.

**Phase 1 — Close the near-complete modules (fast wins, validates the pattern):**
Bond, Cash Management, Letters. These are closest to parity; finishing them end-to-end (including tests) sets the template every later module should follow.

**Phase 2 — Core operational parity:**
Directory (Clients), Operations (Clearance), Fleet (Transportation), Fuel Management, Notifications, Documents, Reports & Analytics.

**Phase 3 — The two big lifts (scope as their own mini-projects):**
Finance/Payroll and Inventory — both are entire subsystems that don't exist yet, not incremental additions.

**Ongoing:** Payments/billing hardening and observability should land before any second real tenant is onboarded, independent of module phase.

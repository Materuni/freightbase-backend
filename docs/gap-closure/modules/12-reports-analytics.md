# Module 12: Reports & Analytics

**Status:** 🟡 Partial
**Owner:** _unassigned_
**Thosmamis reference:** `apps/reports/{models/report_job.py, registry.py, views/{base.py, bond_management.py, cash_management.py, fuel_management.py, transportation.py, clearance_reports.py, customer_outstanding.py, inventory_management.py, branch_transactions.py, documents.py}, services/{bond_management.py, cash_management.py, fuel_management.py, transportation.py, customer_outstanding.py, excel.py, pdf.py, document.py, document_handlers.py}}`, `test_customer_outstanding.py`
**Freightbase location:** `apps/analytics/{models/report_job.py, registry.py, services.py, views.py}`
**Verification:** models + views + services read directly in both repos — the dashboard view found here is a real positive surprise, but Thosmamis's report surface area is far larger than the registry-only pass showed

## Current state in Freightbase

Two things confirmed by reading `views.py` in full, one good and one a gap. **The good news:** `AnalyticsView` is a genuinely well-built dashboard endpoint — not a stub. It computes real KPIs across every existing module (clients, vehicles, trips, clearance files, invoices with billed/paid/outstanding, fuel liters/cost, bond chassis totals, cash request approval stats, container deposits held, letters pending/sent), six-month monthly revenue and trip trend series, top-6 clients by billing, and per-module status breakdowns (trip/clearance/invoice/fleet/bond/cash/deposit/letter/client/fuel-order status distributions) — all in one request. This is more built than the original registry-only pass gave it credit for.

`registry.py`'s 8-report CSV export system and `ReportJobViewSet` (with a `download` action, tenant-scoped, no edit/delete since "a job is a record, not a resource" — a good explicit design choice) round out what exists.

**The gap, now measured against the real Thosmamis surface area rather than just `registry.py`:** Thosmamis's reports app is far larger than a registry — it has **dedicated view+service pairs per module** (bond, cash, fuel, transportation, clearance, inventory, branch transactions), each following a stats → preview → detailed-report pattern, plus **PDF and Excel export** (`services/pdf.py`, `services/excel.py` — not just CSV), a **batch clearance certificate report** and **clearance financial report**, a **legacy-format transportation trip report** (suggesting an existing external stakeholder depends on a specific format — confirm before dropping), and the customer-outstanding report with its own PDF/Excel views, gated by `CanViewClient360`. This is a materially larger scope than "add Finance and Inventory to the registry."

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Report registry breadth | Reports across all 13 modules, each with stats/preview/detail views, not just one CSV builder function | 8 report types (basic CSV dumps), missing anything from Finance/payroll and Inventory | P2 for the missing modules (grows automatically as Modules 5 and 13 get built); P1 for adding stats/preview depth to the existing 8 |
| **PDF / Excel export** | `services/pdf.py`, `services/excel.py` used across bond, cash, fuel, customer-outstanding reports | **CSV only** | P1 — confirm which reports actually need this with the business (don't build both formats for all 8+ report types speculatively) |
| Async/background reports | `ReportJob` used for genuinely long-running reports (background Celery job, not synchronous) | `ReportJob` model + `ReportJobViewSet` exist with the right shape (status, file, download action) but registry is explicitly synchronous-only per its own doc comment | P1 for any report that won't stay fast as data grows — customer-outstanding-report-style aggregations especially |
| Customer outstanding report | Dedicated preview/PDF/Excel views + service, gated `CanViewClient360`, `test_customer_outstanding.py` — cross-references invoices, payments, and client balances | Not present (blocked on Finance module depth — see Module 5) | P1, but correctly sequenced behind Finance |
| **Batch clearance certificate / financial report** | `ClearanceFilesBatchReportView`, `ClearanceFileFinancialReportView` | Not present | P2 |
| **Legacy-format transportation report** | `TransportationTripGeneralLegacyReportView` — named "legacy," implying a specific external format an existing stakeholder relies on | Not present | P1 if confirmed still needed — check with the business before assuming it's safe to drop |
| Per-module stats/insights views | `BondInsightsView`, `CashRequestInsightsView`, `FuelInsightsView`, `InventoryInsightsView` — module-specific dashboards beyond the one global `AnalyticsView` | Only the single global `AnalyticsView` | P2 — the global dashboard likely covers most of this need already; only build per-module ones if a real usage pattern demands drilling in |

## Freightbase pattern worth keeping
`AnalyticsView`'s single well-built dashboard endpoint and `ReportJobViewSet`'s explicit "no edit/delete, a job is a record" design are both good calls — don't fragment this into Thosmamis's many separate per-module insights views unless a real need for drill-down reporting shows up. Build report *types* (Finance, Inventory) into the existing registry and dashboard first; only add per-module report views if the global dashboard genuinely can't serve a need.

## Tenant-configuration decisions
- [ ] None — the registry pattern itself is inherently extensible per-tenant already (every tenant sees reports for the modules/data in their own schema). No new configurability needed here.
- [ ] **PDF/Excel scope.** Confirm with the business which specific reports need non-CSV export before building a general-purpose PDF/Excel pipeline — Thosmamis applies it selectively (bond, cash, fuel, customer-outstanding), not universally.

## Implementation checklist

- [ ] As each of Module 5 (Finance/Payroll) and Module 13 (Inventory) gets built, add corresponding entries to `REPORT_TYPES` in `registry.py` following the existing pattern (a `_builder(filters)` function + registry entry) — track this as a checklist item *inside those modules' own docs*, not duplicated here
- [ ] Decide which report types are getting slow enough to need to move off the synchronous path (start with customer-outstanding once Finance exists — it was async in Thosmamis for a reason, likely because it aggregates across invoices/payments/clients at scale)
- [ ] Add a Celery-backed async path for reports flagged as needing it, using the existing `ReportJob` model's `status`/`file` fields (already shaped for this)
- [ ] Port customer-outstanding report logic once Finance/Invoice depth (Module 5) is in place — reference Thosmamis's `test_customer_outstanding.py` for the expected calculation behavior
- [ ] Confirm with the business whether the legacy-format transportation report is still needed before deciding to build or drop it
- [ ] Add PDF/Excel export selectively, per the tenant-configuration decision above, once specific reports are confirmed to need it
- [ ] Tests: report output correctness against known fixture data for at least one report per module, async job status transitions once that path exists

## Acceptance criteria
- [ ] Every module with meaningful reporting needs (per its own doc) has a registry entry
- [ ] No report that scans a growing table blocks the request thread — flagged ones run async via `ReportJob`
- [ ] Any report format (PDF/Excel) that's built is backed by a confirmed business need, not spec parity for its own sake

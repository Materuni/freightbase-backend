# Module 12: Reports & Analytics

**Status:** 🟡 Partial
**Owner:** _unassigned_
**Thosmamis reference:** `apps/reports/models/report_job.py`, `apps/reports/registry.py`, `apps/reports/services/`, `test_customer_outstanding.py`
**Freightbase location:** `apps/analytics/{models/report_job.py, registry.py, services.py}`

## Current state in Freightbase

This module is better-designed than its "partial" status suggests — worth calling out explicitly so it doesn't get deprioritized by mistake. `apps/analytics/registry.py` is a clean, deliberately simple report registry: 8 report types already wired (clients, fleet vehicles, trips, clearance files, invoices, cash requests, bond files, letters), each a filterable CSV export with `ReportJob` tracking job history (status, row_count, error_message). The design comment in the file is explicit about scope: "CSV only, synchronous... every report here is a straightforward filtered table dump." That's a reasonable, honest scope for now.

What's missing is depth in two places: report *types* that don't exist yet because their underlying module doesn't exist yet (Finance/payroll, Inventory), and the more complex async reporting Thosmamis does (customer-outstanding report, which is more than a filtered table dump).

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Report registry breadth | Reports across all 13 modules | 8 report types, missing anything from Finance/payroll and Inventory (because those modules don't exist yet) | P2 — grows automatically as Modules 5 and 13 get built; add the report registry entry as part of finishing each of those modules, not as separate work here |
| Async/background reports | `ReportJob` used for genuinely long-running reports (background Celery job, not synchronous) | `ReportJob` model exists with the right shape (status, file, row_count) but registry is explicitly synchronous-only per its own doc comment | P1 for any report that won't stay fast as data grows — customer-outstanding-report-style aggregations especially |
| Customer outstanding report | Dedicated logic in `apps/reports` + `test_customer_outstanding.py` — cross-references invoices, payments, and client balances | Not present (blocked on Finance module depth — see Module 5) | P1, but correctly sequenced behind Finance |
| Report format options | CSV (confirm if Thosmamis also does PDF/Excel — check `utils/` in Thosmamis reports app) | CSV only, by design | P2 — revisit only if a real tenant asks for PDF/Excel; don't build ahead of demand |

## Tenant-configuration decisions
- [ ] None — the registry pattern itself is inherently extensible per-tenant already (every tenant sees reports for the modules/data in their own schema). No new configurability needed here.

## Implementation checklist

- [ ] As each of Module 5 (Finance/Payroll) and Module 13 (Inventory) gets built, add corresponding entries to `REPORT_TYPES` in `registry.py` following the existing pattern (a `_builder(filters)` function + registry entry) — track this as a checklist item *inside those modules' own docs*, not duplicated here
- [ ] Decide which report types are getting slow enough to need to move off the synchronous path (start with customer-outstanding once Finance exists — it was async in Thosmamis for a reason, likely because it aggregates across invoices/payments/clients at scale)
- [ ] Add a Celery-backed async path for reports flagged as needing it, using the existing `ReportJob` model's `status`/`file` fields (already shaped for this)
- [ ] Port customer-outstanding report logic once Finance/Invoice depth (Module 5) is in place — reference Thosmamis's `test_customer_outstanding.py` for the expected calculation behavior
- [ ] Tests: report output correctness against known fixture data for at least one report per module, async job status transitions once that path exists

## Acceptance criteria
- [ ] Every module with meaningful reporting needs (per its own doc) has a registry entry
- [ ] No report that scans a growing table blocks the request thread — flagged ones run async via `ReportJob`

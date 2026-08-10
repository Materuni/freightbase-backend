# Module 2: Directory (Clients) — Module-Specific Rules

Adds to (never weakens) the program-wide `../../RULES.md`.

## Sequencing

- Phase B is not a "do it later this sprint" deferral — it's structurally blocked until Modules 3, 4, and 5 exist with enough depth to aggregate from (see `prd.md` §2, `phases.md`). Do not attempt a partial Client 360 (e.g. financial summary only, or files/trips without invoices) as a stopgap — a visibly incomplete 360 view is worse than no 360 view, since it implies completeness it doesn't have.
- When Phase B is eventually picked up: re-run the `RULES.md` §1 re-verification pass again at that time, even though this doc's Phase B design notes were written from a real read of Thosmamis's code on 2026-08-10 — Modules 3/4/5's actual shape by the time they're "ready" may not match what's assumed here (e.g. exact invoice status choices, exact clearance-file field names).

## Tenant-configuration decisions

- `service_type` stays a single choice field (clearance/transport/both), not Thosmamis's two independent booleans. Re-confirmed 2026-08-10, no change from the flat file's original recommendation — revisit only if a real tenant's workflow needs a client to transition between service types with a logged history (Thosmamis's `add_transportation_service()`/`remove_clearance_service()` pattern), which no current requirement calls for.
- No tenant-level configurability needed anywhere in this module — client fields are structural business data, not a business-rule/workflow decision like Module 1's currency list or Module 8's approval levels.

## Permission model note

This module deliberately does **not** use the archetype-gated permission classes (`IsOwnerOrHOD`/`IsFinance`) from Module 1 for Phase A's CRUD — client records are routine operational data any tenant member creates/edits, unlike Branch balances or cash requests. Phase B's `CanViewClient360` is the one place in this module that does gate on archetype, matching Thosmamis's own `ClientOverviewView` (MD/Finance/HOD/superuser only) — don't extend that stricter gate back onto plain Client CRUD when Phase B is built.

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

## Phase B built (2026-08-11) — real differences found from the design doc's assumptions

The 2026-08-10 design notes (`design.md` §5) were written before Modules 3/4/5 existed, from reading Thosmamis alone. Re-verifying against what Freightbase's own `ClearanceFile`/`Trip`/`Invoice`/`InBondFile` actually ended up looking like (all built later in the same broader session) surfaced two real differences, exactly as this file's own sequencing note predicted it might:

- **Bond-file client linkage is simpler in Freightbase, not the same as Thosmamis.** Thosmamis's `InBondDetails` reaches a client either directly (`client` FK) or via its linked clearance file (`clearance_file__client`), needing an OR query. Freightbase's `InBondFile.client` FK is required (not nullable) and there is no `clearance_file` FK on the model at all (it links to `trip` instead) — every bond file is already, always, directly tied to one client. `get_bond_files_queryset()` is a plain `client.bond_files.exclude(status="deleted")`, no `Q()` OR needed.
- **Bond chassis stat field names differ.** Thosmamis's `InBondDetails` has `remaining_chassis_count`/`remaining_chassis_on_exit_status_count`/`exited_chasis_count`. Freightbase's `InBondFile` has `chassis_count`/`released_count`/`exited_count` (cached, recomputed by `refresh_chassis_counts()` whenever a `ChassisUnit` changes — a different, Freightbase-specific mechanism). `get_bond_files_stats()` sums Freightbase's actual field names under matching Freightbase-appropriate keys (`chassis_total`/`released_total`/`exited_total`), not a literal copy of Thosmamis's key names.
- **Clearance status breakdown grouped by `file_status`, not `status`.** Freightbase's `ClearanceFile` (Module 3) splits the generic `StatusModel` soft-delete field (`status`) from the business workflow stage (`file_status`: opened/assigned/submitted/pending/under_finance/closed) — a distinction Thosmamis's own single `status` field doesn't make the same way. The status breakdown groups by `file_status`, since that's what a client-relationship "files by status" summary is actually asking for.
- **Reused each source app's existing full serializer** (`ClearanceFileSerializer`, `TripSerializer`, `InvoiceSerializer`, `InBondFileSerializer`) for the overview's sub-list `results`, rather than building four bespoke lightweight overview-specific serializers the way Thosmamis does (`ClientOverviewFileSerializer`, `ClientOverviewTripSerializer`, etc.). Each already-built serializer is reasonably sized (no deeply nested relations), and maintaining four near-duplicate serializers just to shave a few fields off the response wasn't worth the duplication for this pass — revisit if the overview payload ever needs to be trimmed for size.

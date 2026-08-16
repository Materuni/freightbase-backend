# Module 7: Bond — PRD

**Status:** 🟡 Partial — Phases A (bond financial layer: invoicing + payment) and B (workflow completions) done; Phase C (automation/dashboards) not started
**Last verified against live code:** 2026-08-12, re-verification pass against `thosmamis_backend` (the correct reference repo). `apps/bond/models/{account,base,chassis,config,exbond,extension,inbond,invoice}.py`, `services/invoices.py`, `views/inbond_views.py`, `admin.py`, `urls.py`, `tasks.py` read in full. Freightbase's existing `apps/bond` state confirmed directly — matches the flat file's (`modules/07-bond.md`, left in place) own characterization exactly, no drift.

## 1. Why this module matters

Bonded-warehouse cargo tracking is a real customs-compliance workflow: cargo enters under a bond guarantee, gets tracked chassis-by-chassis through release/exit, and the tenant is billed a recurring agency fee for every cycle a chassis sits unresolved. Freightbase's current `apps/bond` has the core record-keeping (accounts, in-bond files, chassis units, ex-bond releases, extensions) with working lifecycle actions — genuinely the strongest-parity module in this program at the workflow level. What's missing is the money: there is no invoice model, no payment-recording path, and therefore no way the billing side of bonded-warehouse operations actually functions yet.

## 2. Scope

**Phase A (this pass) — Bond financial layer:**
- `InBondFile.agency_fee` (new field — Thosmamis's `InBondDetails.agency_fee` has no Freightbase equivalent yet, and the invoice-amount calculation needs it)
- `ChassisUnit.cleared` (new field — distinct from `released`/`exited`; means "assigned to an ex-bond," gates whether a unit still accrues new billing cycles. Set by Phase B's `create-exbond` action; needed now because the invoice due-state calculation already depends on it)
- `BondInvoice` — cycle-based billing (`cycle_start`/`cycle_end`, `amount`, `payment_status`, `number_of_units`), one active invoice per cycle per bond file
- `BondPaymentHistory` — payment records against an invoice, linked to specific chassis (M2M), rolling up into `BondInvoice.payment_status`
- `BondInvoiceService` — cycle-math (`current_cycle()`), due-state detection (`get_due_state()`), and generation (`generate_due_cycle_invoice()`/`generate_due_for_all_bonds()`), ported from Thosmamis's own service
- **A real, working payment-recording endpoint** — see `rules.md`'s decision entry: Thosmamis's own `BondPaymentHistory` has no API create path at all (admin-only), a genuine incomplete feature in the reference implementation, not a considered design choice. Built as a working feature here rather than ported broken.
- `generate-due-invoice` action on `InBondFileViewSet`

**Phase B (next pass) — Workflow completions:**
- `close` action on `InBondFileViewSet` (blocks unless every chassis has exited)
- `create-exbond` action (assigns chassis to an ex-bond, sets `cleared=True`)
- `remove-chassis` action (unlink chassis not yet cleared/released/exited)
- Bulk chassis release/exit scoped to one ex-bond (`update-exbond-chassis-status`)

**Phase C (later pass) — Automation & dashboards:**
- `BondAutomationConfig` (tenant-scoped singleton: extension reminder lead time, forced-autocreate policy)
- `due-extensions`/`due-invoices` "what needs attention" dashboard endpoints
- Extension → letter generation (`generate-letter`) — depends on Module 9 (Letters) having enough depth; sequence after that module, not before

**Not scoped, deliberately deferred:**
- Celery-scheduled automation (`tasks.py`'s `process_bond_extension_due_and_overdue`/`generate_bond_monthly_invoices_due`/etc.) — Freightbase's task-scheduling setup hasn't been confirmed as part of this program yet; the underlying service methods these tasks call are built in Phase A/C, so wiring a schedule on top is a small addition once that infrastructure question is answered, not blocked by this module.

## 3. User stories

- As a bond clerk, I need each in-bond file to accrue a recurring agency-fee invoice for every billing cycle its chassis remain unresolved, so bonded-warehouse storage is actually billed.
- As finance, I need to record a payment against a bond invoice — linked to the specific chassis it covers — and have the invoice's payment status update automatically, so partial payments are tracked accurately.
- As a bond clerk, I need to close a bond file once every chassis has exited, create an ex-bond release for a subset of chassis, and remove chassis that were added in error — all as real, guarded actions.

## 4. Acceptance criteria

- [x] A bond file's billing cycle is computed correctly (matches Thosmamis's `current_cycle()` date math exactly) and generates one invoice per cycle, not duplicated.
- [x] A payment recorded against an invoice updates `payment_status` correctly (not_paid → partially_paid → paid) based on cumulative payments vs. invoice amount.
- [x] (Phase B) `close`/`create-exbond`/`remove-chassis`/bulk chassis-status actions exist with the same guards Thosmamis enforces (no closing with unresolved chassis, no double-assigning a cleared chassis, etc.).
- [ ] (Phase C) Automation config and due-dashboards exist; extension letter generation deferred until Module 9 has depth.

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 2 (Directory/Clients) | `InBondFile.client` FK | Met — 🟢 feature-complete |
| Module 4 (Fleet/Transportation) | `InBondFile.trip` FK (optional) | Met — 🟢 feature-complete |
| Module 3 (Operations/Clearance) | `InBondFile.clearance_file` is not actually present in Freightbase's model (Thosmamis has it) — confirmed not a gap worth chasing this pass, since `client`/`trip` already cover bond-file sourcing | — |

| Blocks | Why |
|---|---|
| Module 9 (Letters) | Phase C's `generate-letter` action needs Module 9's letter-generation depth to exist first |

## 6. Success metrics

- Zero duplicate invoices generated for the same bond file + cycle (enforced by a real uniqueness constraint, not just application-level care).
- A payment's chassis linkage and the invoice's payment_status stay consistent under concurrent payment recording — verified by a concurrency test, matching this program's standing rule for anything touching money.

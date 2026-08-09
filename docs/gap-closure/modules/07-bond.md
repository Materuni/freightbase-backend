# Module 7: Bond

**Status:** 🟢 Near-complete
**Owner:** _unassigned_
**Thosmamis reference:** `apps/bond/{models/{account.py, base.py, chassis.py, config.py, exbond.py, extension.py, inbond.py, invoice.py}, views/inbond_views.py, services/{automation.py, extension_letters.py, extensions.py, invoices.py}}`
**Freightbase location:** `apps/bond/{models/{account.py, chassis.py, exbond.py, extension.py, inbond.py}, views/{account.py, chassis.py, exbond.py, extension.py, inbond.py}}`
**Verification:** models + views read directly in both repos — confirms near-complete status at the action level too, with the same billing-side gap as the models-only pass found

## Current state in Freightbase

The core bonded-warehouse workflow is there and looks well ported, at the view/action level as well as the model level: `ChassisUnitViewSet` has working `release`/`exit` actions, `BondExtensionViewSet` has working `approve`/`reject` actions, and their underlying model methods (`mark_released()`, `mark_exited()`) look correct. This really is the strongest parity of any module — treat it as the reference example for how a "finished" module doc should look once other modules catch up.

What's missing, confirmed by reading `inbond_views.py`'s full action list, is a slightly longer list than the models-only pass showed, though it clusters around the same billing gap already identified: `InBondFileViewSet` (Freightbase) has **no custom actions at all**, while Thosmamis's equivalent has `close`, `create-exbond` (auto-generates an ExBondFile from an inbond file), `remove-chassis`, `update-exbond-chassis-status` (bulk release/exit chassis on a specific exbond), `create-extension` + `generate-letter` (an extension can generate a formal letter — a real cross-module integration with Module 9/Letters, not previously flagged), `generate-due-invoice`, `automation-config` (GET/PATCH), and `due-extensions`/`due-invoices` (dashboard-style "what needs attention" listings). Freightbase currently creates extensions via a direct POST to `BondExtensionViewSet` rather than a nested inbond action — functionally fine, just a different API shape worth noting for frontend integration.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Bond security | `BondSecurity`: separate from `BondAccount`, its own security number, validity period, amount, running balance, credit/debit totals | None — only `BondAccount` exists | P1 |
| Bond invoicing | `BondInvoice`: invoice per billing cycle (cycle_start/end), amount, payment status, unit count | None | P0 (bonded warehouse billing doesn't work without this) |
| Bond payment history | `BondPaymentHistory`: payment records linked to specific chassis numbers (M2M), drives invoice payment-status updates | None | P0 |
| Automation config | `BondAutomationConfig` + `automation-config` GET/PATCH action | None | P2 |
| **Inbond close action** | `close` action | None (only status field, if present at all — verify) | P1 |
| **Auto-create exbond from inbond** | `create-exbond` action | None — must be created manually/separately | P1 |
| **Bulk chassis release/exit on exbond** | `update-exbond-chassis-status`, `remove-chassis` actions | None — `ChassisUnitViewSet.release`/`exit` exist but only one-at-a-time, not scoped to an exbond's chassis list | P2 |
| **Extension → letter generation** | `generate-letter` action on an extension — cross-module integration with Letters | None | P2 — depends on Module 9 (Letters) existing |
| **Due-soon dashboards** | `due-extensions`/`due-invoices` — "what needs attention" listing endpoints, likely powering the extension-reminder automation | None | P2 |
| Account field naming | `security_account_no` | `account_number` (renamed, fine — just note for anyone cross-referencing) | — |
| Guarantee amount tracking | `total_credit_amount` / `total_debit_amount` on `BondAccount` | Only `current_balance` (net) — check if the credit/debit split is needed for reconciliation/audit or if net balance is sufficient | P2 |

## Tenant-configuration decisions

- [ ] `BondAutomationConfig` (extension reminder lead time, autocreate grace period) is naturally per-tenant — make it a tenant-scoped singleton/config row, not a global setting.
- [ ] Everything else here is a straight port — no new business-rule decisions needed, bonding regulations are external (customs authority) constraints, not something to make configurable per tenant.

## Implementation checklist

- [ ] `BondSecurity` model, migration, serializer, views
- [ ] `BondInvoice` model (cycle-based billing) — this is the priority item, confirm with business how billing cycles are currently generated in Thosmamis (manual vs. scheduled) before building. Check `apps/bond/services/invoices.py` in Thosmamis for the exact generation logic before reimplementing from scratch
- [ ] `BondPaymentHistory` model with M2M to chassis numbers, wired to update `BondInvoice.payment_status`
- [ ] `close` action on `InBondFileViewSet`
- [ ] `create-exbond` action (check `services/automation.py`/`services/extensions.py` in Thosmamis for the exact auto-creation rules)
- [ ] `BondAutomationConfig` as a tenant-scoped config model + `automation-config` action
- [ ] `due-extensions`/`due-invoices` dashboard endpoints
- [ ] `generate-letter` action on extensions (sequence after Module 9/Letters has enough depth)
- [ ] Verify `current_balance` alone is sufficient or add `total_credit_amount`/`total_debit_amount` if reconciliation reports need the split
- [ ] Tests: invoice generation for a billing cycle, payment application against an invoice, chassis-to-payment linkage, close-with-open-chassis rejection, extension reminder logic once automation config is built

## Acceptance criteria
- [ ] A bond account's full lifecycle — security, invoicing, payment, extension — can be run end to end and matches Thosmamis's numbers on a parallel test case
- [ ] This module can be marked fully complete in the master tracker once the invoice/payment gap above is closed

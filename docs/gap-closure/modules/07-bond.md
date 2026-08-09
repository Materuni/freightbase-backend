# Module 7: Bond

**Status:** 🟢 Near-complete
**Owner:** _unassigned_
**Thosmamis reference:** `apps/bond/models/{account.py, base.py, chassis.py, config.py, exbond.py, extension.py, inbond.py, invoice.py}`
**Freightbase location:** `apps/bond/models/{account.py, chassis.py, exbond.py, extension.py, inbond.py}`

## Current state in Freightbase

The core bonded-warehouse workflow is there and looks well ported: `BondAccount`, `ChassisUnit`, `ExBondFile`, `BondExtension`, `InBondFile` all exist with field sets that closely track Thosmamis's originals (e.g. `InBondFile` has the full location/close-status/chassis-count tracking). This is the strongest parity of any module — treat it as the reference example for how a "finished" module doc should look once other modules catch up.

What's actually missing, though, isn't cosmetic: the **billing side of bonding** (`BondInvoice`, `BondPaymentHistory`) and the **security/guarantee side** (`BondSecurity`) aren't ported, and neither is the automation config.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Bond security | `BondSecurity`: separate from `BondAccount`, its own security number, validity period, amount, running balance, credit/debit totals | None — only `BondAccount` exists | P1 |
| Bond invoicing | `BondInvoice`: invoice per billing cycle (cycle_start/end), amount, payment status, unit count | None | P0 (bonded warehouse billing doesn't work without this) |
| Bond payment history | `BondPaymentHistory`: payment records linked to specific chassis numbers (M2M), drives invoice payment-status updates | None | P0 |
| Automation config | `BondAutomationConfig`: extension reminder lead days, forced-autocreate toggle + grace days | None | P2 |
| Account field naming | `security_account_no` | `account_number` (renamed, fine — just note for anyone cross-referencing) | — |
| Guarantee amount tracking | `total_credit_amount` / `total_debit_amount` on `BondAccount` | Only `current_balance` (net) — check if the credit/debit split is needed for reconciliation/audit or if net balance is sufficient | P2 |

## Tenant-configuration decisions

- [ ] `BondAutomationConfig` (extension reminder lead time, autocreate grace period) is naturally per-tenant — make it a tenant-scoped singleton/config row, not a global setting.
- [ ] Everything else here is a straight port — no new business-rule decisions needed, bonding regulations are external (customs authority) constraints, not something to make configurable per tenant.

## Implementation checklist

- [ ] `BondSecurity` model, migration, serializer, views
- [ ] `BondInvoice` model (cycle-based billing) — this is the priority item, confirm with business how billing cycles are currently generated in Thosmamis (manual vs. scheduled) before building
- [ ] `BondPaymentHistory` model with M2M to chassis numbers, wired to update `BondInvoice.payment_status`
- [ ] `BondAutomationConfig` as a tenant-scoped config model
- [ ] Verify `current_balance` alone is sufficient or add `total_credit_amount`/`total_debit_amount` if reconciliation reports need the split
- [ ] Tests: invoice generation for a billing cycle, payment application against an invoice, chassis-to-payment linkage, extension reminder logic if automation config is built

## Acceptance criteria
- [ ] A bond account's full lifecycle — security, invoicing, payment, extension — can be run end to end and matches Thosmamis's numbers on a parallel test case
- [ ] This module can be marked fully complete in the master tracker once the invoice/payment gap above is closed

# Module 7: Bond — Module-Specific Rules

## Sequencing rules specific to this module

Phase B (workflow completions) and Phase C (automation/dashboards) can proceed independently of each other if picked up out of order, but Phase C's `generate-letter` action specifically must wait on Module 9 (Letters) having real depth — do not build a stub/placeholder letter path just to unblock it.

## Decision (2026-08-12): a real payment-recording endpoint, not a port of Thosmamis's admin-only gap

Read Thosmamis's `apps/bond/urls.py`, `views/inbond_views.py`'s full `get_permissions()` action set, and `admin.py` before deciding this. Finding: Thosmamis's `BondPaymentHistory` model exists (with an `included_chassis_numbers` M2M and a `payment_status`-relevant shape) but **there is no API endpoint anywhere in the bond app that creates one.** `urls.py` registers exactly one router (`InBondDetailsViewSet` at `files/`) — no `BondInvoiceViewSet`/`BondPaymentHistoryViewSet` exists. `get_permissions()` references action names (`add_payment`, `bulk_set_payment_status`, `replace_invoices`, `recalculate_cycle_balances`) that grep confirms are never defined as methods anywhere in the app — vestigial permission code for actions that were planned but never built. Payments can only be entered through Django admin.

This is a genuine incomplete feature in the reference implementation, not a considered design choice to defer to (unlike, say, Module 6's tire-barter deferral, which was a real human scope decision). Since this module's whole point is making bonded-warehouse billing actually work, and a payment model nobody can write to via the API doesn't do that, Freightbase builds a real `BondInvoiceViewSet.add_payment` action: creates a `BondPaymentHistory`, links chassis, and recomputes `payment_status` from cumulative payments — matching the shape Thosmamis's own model clearly intended but never finished wiring. This is the same class of fix already applied elsewhere in this program (Module 3's real fix, Module 6's `order_status='rejected'` fix) — closing a genuine gap found in the reference implementation, not guessing at new business logic.

**One new guard beyond what Thosmamis's incomplete version would have had:** `record_payment()` rejects an amount that would push cumulative payments past the invoice's `amount` (no overpayment). Thosmamis has no equivalent check to port (there's no working create path to have one), so this is a deliberate, reasonable addition rather than a "port," documented here so it isn't mistaken for an assumption made without basis.

## Tenant-configuration decisions already made for this module

- Currency is not modeled per-invoice — `BondInvoice.amount`/`agency_fee` are plain decimals with no currency field, matching Thosmamis exactly (bond fees are implicitly in the tenant's local currency, unlike Modules 5/6/8 which are explicitly multi-currency). Not an oversight — confirmed Thosmamis's own `BondInvoice`/`InBondDetails` have no currency field either.
- `BondAutomationConfig` (Phase C) is naturally per-tenant — will be a tenant-scoped singleton/config row (same `get_or_create_default()` shape as `CashSystemConfiguration`), not a global setting, when that phase is built.

## Exceptions to the default testing/verification rules

None. `BondInvoice._next_invoice_number()` gets the same concurrency test every other sequential-numbering allocator in this program has. Payment recording gets a concurrency test too, per `RULES.md` §5's standing rule for anything touching money.

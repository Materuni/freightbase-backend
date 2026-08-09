# Module 13: Inventory (Tires)

**Status:** 🔴 Not started — biggest lift alongside Finance/Payroll
**Owner:** _unassigned_
**Thosmamis reference:** `apps/inventory/{models/{tire_specification.py, tire_inventory.py, tire_stock_transaction.py, tire_sale.py, tire_exchange.py, warehouse_inventory.py}, views/{tire_specification_views.py, tire_inventory_views.py, tire_sale_views.py, exchange_views.py, warehouse_views.py, stock_transaction_views.py, report_views.py}, services/{inventory.py, tire_sale.py, exchange.py, warehouse.py}}`
**Freightbase location:** none — app does not exist yet (confirmed by a repo-wide search, not just an app-directory check)
**Verification:** models + views + service docstrings read directly in Thosmamis — this surfaced an important correction to the original pass's assumption

## Current state

No `inventory` app exists in Freightbase. This is a genuinely separate secondary business line inside Thosmamis (tire stock and sales, tied to fleet maintenance) bolted onto the core clearance/transport business. Scope this as its own mini-project, same as Finance/Payroll (Module 5) — don't try to fold it into another module's phase.

**Correction to the original pass: the `TireExchange` model/endpoint specifically is deprecated — but the underlying tire-value-to-fuel-credit mechanism is still alive, just accessed differently.** The first pass flagged `TireExchange` and `liters_per_tire` fields as evidence of an active tire-for-fuel-value integration. Reading `TireExchangeViewSet.create_exchange`'s docstring directly is precise: **"DEPRECATED: Use tire-sales/create-sale/ instead. Tire exchanges for fuel credit are deprecated; use tire sales (cash income) with optional deposit to provider."** But reading Module 6's `FuelProviderViewSet.allocate_from_inventory`/`consume_tires` actions (no deprecation notice on either) shows they call `SettlementLedgerService.allocate_tires_to_provider`/`record_tire_withdrawal` directly — a still-live path for crediting a provider's balance from tire inventory that doesn't go through the deprecated `TireExchange` model at all. So there are two related-but-distinct things: (1) `TireExchange` the model/viewset — deprecated, don't port; (2) tire-inventory-to-provider-balance settlement via `SettlementLedgerService` (Module 6) and `TireSale.deposit_to_provider` — both still active, both worth porting. Coordinate the exact mechanism with the business (do current users go through `TireSale` or the provider's `allocate-from-inventory` action day to day?) before finalizing which one Freightbase should treat as primary.

**Before writing code:** confirm with the business whether every tenant needs this, or whether it's specific to how Kezmak's first client happens to operate (a tire trading side-business alongside clearance/transport). If it's client-specific rather than a general SaaS feature, it may belong behind a plan entitlement (`apps.billing.Entitlement`) rather than being ported into every tenant's schema by default — worth deciding before building, since it changes the implementation approach (whether it's in `TENANT_APPS` unconditionally or gated).

## What needs to be built — this is a from-scratch design based on the Thosmamis source

| Thosmamis model | What it does | Key fields/logic to preserve |
|---|---|---|
| `TireSpecification` | Catalog of tire specs (a "SKU") | code (unique), brand, size, ply_rating, liters_per_tire (used for fuel-value exchange calculations — this ties inventory to the fuel module), default_currency, default_value_per_tire |
| `TireInventoryLot` | A received batch/lot of tires | reference_code, quantity_received, quantity_available (depletes as sold/exchanged), liters_per_tire_snapshot + value_per_tire_snapshot (frozen at receipt time, so later spec-default changes don't retroactively alter historical lot value), currency, received_date, supplier_name |
| `TireStockTransaction` | Ledger entry for every stock movement | transaction_type (choices — receipt/sale/exchange/adjustment, confirm exact set from Thosmamis), quantity_change, balance_after (running balance, same pattern as `TruckFuelTransaction` in Module 6), reference_code, metadata (JSON) |
| `TireSale` | **Current, active path.** Sale of tires to a customer | quantity_sold, unit_price, total_amount, currency, sale_date, `deposit_to_provider` + `deposit_amount` (optional deposit of sale proceeds to a fuel provider account — the still-active half of the old exchange concept), approval_status. Views: `create-sale` action + `approve` action on `TireSaleViewSet` |
| `TireExchange` | **Deprecated** — do not port as new functionality, see note above | quantity_exchanged, liters_per_tire, total_liters_value, total_currency_value — kept here only for reference in case historical data migration needs it |
| `WarehouseInventory` | General (non-tire) warehouse stock, linked to a branch | quantity_on_hand, source_type, supplier_name, purchase_cost/currency/date, batch_reference. Views: `add-stock` + `adjust` actions on `WarehouseInventoryViewSet` |

Additional views confirmed beyond the models: `TireInventoryLotViewSet` has `receipts` and `add-stock` actions (receiving new stock into a lot); `TireStockTransactionViewSet` is list-only (read-only ledger, as expected for an audit trail); `WarehouseStockSummaryView` is a dedicated report endpoint.

## Tenant-configuration decisions

- [ ] **Whether this module exists per-tenant at all** (entitlement-gated vs. universal) — this is the first decision, before any modeling.
- [ ] **Currency handling** — same pattern as other modules, follow whatever gets decided in Module 1.
- [ ] ~~Tire-for-fuel exchange business rule~~ — resolved: it's deprecated in Thosmamis itself. Build `TireSale`'s deposit-to-provider flow (still active), not `TireExchange`.

## Implementation checklist

**Phase A — Decisions & scaffolding**
- [ ] Confirm scope decision above with the business before writing models
- [ ] Create `apps/inventory` app; add to `TENANT_APPS` (or gate via entitlement per decision)

**Phase B — Core stock tracking**
- [ ] `TireSpecification` model
- [ ] `TireInventoryLot` model, with snapshot-at-receipt pattern for value/liters (don't let historical lots shift when the spec's defaults change later) + `receipts`/`add-stock` actions
- [ ] `TireStockTransaction` ledger model, read-only API (list only, matching Thosmamis — it's an audit trail, not an editable resource) with running-balance logic (mirror the pattern from `TruckFuelTransaction` in Module 6 — same shape of problem)
- [ ] Migration, serializers, views
- [ ] Tests: stock balance correctness across a sequence of receipts/sales, snapshot immutability

**Phase C — Sale workflow (build this, not the exchange path)**
- [ ] `TireSale` model + `create-sale` and `approve` actions, with the optional `deposit_to_provider`/`deposit_amount` flow — coordinate with Module 6's provider financial account (`deposit-cash` action) since this is where the two modules actually connect
- [ ] `WarehouseInventory` model, FK'd to Module 1's `Branch` once that exists, + `add-stock`/`adjust` actions
- [ ] `WarehouseStockSummaryView`-equivalent report endpoint
- [ ] Tests: sale reduces available stock correctly, deposit-to-provider correctly credits the provider's balance (Module 6)

## Acceptance criteria
- [ ] A tire lot's full lifecycle — receipt, sale, running balance — is trackable and matches Thosmamis's numbers on a parallel test case
- [ ] A tire sale's optional deposit-to-provider correctly updates the provider's balance in Module 6
- [ ] `TireExchange` is *not* built as new functionality — confirmed as deprecated, not silently ported out of habit
- [ ] The scope decision (universal vs. entitlement-gated) is documented and implemented, not left ambiguous

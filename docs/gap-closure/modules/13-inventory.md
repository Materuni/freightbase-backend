# Module 13: Inventory (Tires)

**Status:** 🔴 Not started — biggest lift alongside Finance/Payroll
**Owner:** _unassigned_
**Thosmamis reference:** `apps/inventory/models/{tire_specification.py, tire_inventory.py, tire_stock_transaction.py, tire_sale.py, tire_exchange.py, warehouse_inventory.py}`
**Freightbase location:** none — app does not exist yet

## Current state

No `inventory` app exists in Freightbase. This is a genuinely separate secondary business line inside Thosmamis (tire stock, sales, and exchange — likely tied to fleet maintenance and possibly resale) bolted onto the core clearance/transport business. Scope this as its own mini-project, same as Finance/Payroll (Module 5) — don't try to fold it into another module's phase.

**Before writing code:** confirm with the business whether every tenant needs this, or whether it's specific to how Kezmak's first client happens to operate (a tire trading side-business alongside clearance/transport). If it's client-specific rather than a general SaaS feature, it may belong behind a plan entitlement (`apps.billing.Entitlement`) rather than being ported into every tenant's schema by default — worth deciding before building, since it changes the implementation approach (whether it's in `TENANT_APPS` unconditionally or gated).

## What needs to be built — this is a from-scratch design based on the Thosmamis source

| Thosmamis model | What it does | Key fields/logic to preserve |
|---|---|---|
| `TireSpecification` | Catalog of tire specs (a "SKU") | code (unique), brand, size, ply_rating, liters_per_tire (used for fuel-value exchange calculations — this ties inventory to the fuel module), default_currency, default_value_per_tire |
| `TireInventoryLot` | A received batch/lot of tires | reference_code, quantity_received, quantity_available (depletes as sold/exchanged), liters_per_tire_snapshot + value_per_tire_snapshot (frozen at receipt time, so later spec-default changes don't retroactively alter historical lot value), currency, received_date, supplier_name |
| `TireStockTransaction` | Ledger entry for every stock movement | transaction_type (choices — receipt/sale/exchange/adjustment, confirm exact set from Thosmamis), quantity_change, balance_after (running balance, same pattern as `TruckFuelTransaction` in Module 6), reference_code, metadata (JSON) |
| `TireSale` | Sale of tires to a customer | quantity_sold, unit_price, total_amount, currency, sale_date, `deposit_to_provider` + `deposit_amount` (interesting — implies tire sales can involve a deposit-to-supplier flow, verify exact business meaning before building), approval_status |
| `TireExchange` | Exchanging tires for fuel value (ties to Module 6) | quantity_exchanged, liters_per_tire, total_liters_value, total_currency_value, currency, exchange_date, exchange_type |
| `WarehouseInventory` | General (non-tire) warehouse stock, linked to a branch | quantity_on_hand, source_type, supplier_name, purchase_cost/currency/date, batch_reference |

Note the fuel-value linkage: `TireSpecification.liters_per_tire` and `TireExchange`'s liters fields suggest tires can be exchanged for fuel value in this business — this is a real integration point with Module 6 (Fuel Management), not an isolated subsystem. Confirm this business rule with the team before building either module in isolation, so the linkage isn't bolted on awkwardly afterward.

## Tenant-configuration decisions

- [ ] **Whether this module exists per-tenant at all** (entitlement-gated vs. universal) — see note above, this is the first decision, before any modeling.
- [ ] **Currency handling** — same pattern as other modules, follow whatever gets decided in Module 1.
- [ ] **Tire-for-fuel exchange business rule** — confirm this is a general capability worth keeping generic, or specific enough to Kezmak's first client that it should be tenant-optional (entitlement-gated) independent of the rest of inventory.

## Implementation checklist

**Phase A — Decisions & scaffolding**
- [ ] Confirm scope decision above with the business before writing models
- [ ] Create `apps/inventory` app; add to `TENANT_APPS` (or gate via entitlement per decision)

**Phase B — Core stock tracking**
- [ ] `TireSpecification` model
- [ ] `TireInventoryLot` model, with snapshot-at-receipt pattern for value/liters (don't let historical lots shift when the spec's defaults change later)
- [ ] `TireStockTransaction` ledger model with running-balance logic (mirror the pattern from `TruckFuelTransaction` in Module 6 — same shape of problem)
- [ ] Migration, serializers, views
- [ ] Tests: stock balance correctness across a sequence of receipts/sales/exchanges, snapshot immutability

**Phase C — Sale & exchange workflows**
- [ ] `TireSale` model with approval workflow (confirm approval stages against Thosmamis)
- [ ] `TireExchange` model, wired to Module 6's fuel balance/transaction models if the fuel-value linkage is confirmed as a real business rule
- [ ] `WarehouseInventory` model, FK'd to Module 1's `Branch` once that exists
- [ ] Tests: sale reduces available stock correctly, exchange correctly credits fuel value to the linked truck balance

## Acceptance criteria
- [ ] A tire lot's full lifecycle — receipt, sale/exchange, running balance — is trackable and matches Thosmamis's numbers on a parallel test case
- [ ] The tire-for-fuel exchange (if confirmed as a real rule) correctly updates the linked truck's fuel balance in Module 6
- [ ] The scope decision (universal vs. entitlement-gated) is documented and implemented, not left ambiguous

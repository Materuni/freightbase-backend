# Module 6: Fuel Management — Architecture

## 1. System context

`apps.fuel` is an existing `TENANT_APPS` entry. `FuelOrder`/`FuelProvider`/`FuelStation` already exist as bare CRUD; this phase extends `FuelOrder` in place and adds `FuelOrderApproval` alongside it — no new app needed. `FuelOrder.trip`/`truck_assignment` FK into `apps.transportation` (tenant-scoped, same schema, no cross-schema concern). Approval reuses `apps.cash.CashSystemConfiguration` directly via cross-app import — matches this program's established precedent of reusing another module's already-proven mechanism rather than duplicating it (e.g. Module 5 reusing `apps.branches`' branch-debit pattern).

## 2. Data model (Phase A)

### `FuelOrder` (extended)
| Field | Type | Notes |
|---|---|---|
| `order_number` | CharField, unique, `editable=False` | server-generated, `FO-{year}-{seq:04d}`, concurrency-safe (`select_for_update` + retry pattern, matching `ClearanceFile`/`CashRequest`/`Invoice`) |
| `order_source` | choice: cargo/office/clearance, default cargo | `office`/`clearance` sources are accepted but their asset-linking (`OfficeAsset`) isn't built yet — see `rules.md` |
| `vehicle` | FK → `fleet.Vehicle` (existing) | kept nullable — Thosmamis has no direct vehicle FK (ties to trip/truck_assignment instead), but Freightbase's existing field already serves office/clearance orders that have no trip |
| `trip` / `truck_assignment` | FK → `transportation.Trip`/`TruckAssignment`, nullable | cargo orders |
| `clearance_file` | FK → `clearance.ClearanceFile` (existing), nullable | clearance orders |
| `provider` / `station` | FK → `fuel.FuelProvider`/`FuelStation` (existing) | `provider` required, `station` optional |
| `liters_requested` / `liters_approved` / `liters_issued` | Decimal | `approved`/`issued` nullable until reached |
| `currency` | choice TZS/USD/ZMW, default TZS | new |
| `unit_price` (existing) | Decimal | manual rate per liter — no `FuelPriceSnapshot` yet (Phase D) |
| `total_cost` (existing, repurposed) | Decimal | computed on `save()`: `liters_issued or liters_requested) * unit_price` |
| `payment_type` | choice: deposit/credit, default deposit | new |
| `order_status` | choice: pending/approved/issued/rejected/cancelled | **`rejected` added as its own status** — see rules.md, a real fix over Thosmamis's own gap |
| `requested_by` | FK → `accounts.User`, required | |
| `approved_by`/`approved_at`, `issued_by`/`issued_at` | FK/DateTime | |
| `notes` / `reference_code` | Text/Char | |

### `FuelOrderApproval` (new)
Mirrors `apps.cash.models.request_approval.RequestApproval` field-for-field, substituting `fuel_order` for `cash_request` and `approved_liters` for `approved_amount`: `fuel_order` FK, `level` (1/2), `approver` FK, `status` (approved/rejected), `approved_liters`, `notes`, `decided_at`. `unique_together = (fuel_order, level)` — one decision per level, matching `RequestApproval`'s own row-per-completed-decision design (no pre-created "Pending" placeholder row, unlike Thosmamis's `FuelOrderApproval`).

## 3. Data-flow maps (RULES.md §4 template)

### FuelOrder.approve / reject / issue / cancel
- **Source:** `POST /api/v1/fuel/fuel-orders/{id}/{approve|reject|issue|cancel}/`
- **Used by:** nothing downstream yet (Phase C's truck fuel ledger would consume `issued` events once built)
- **Altered by:** `FuelOrder.next_required_level()`/`record_approval_decision()` (mirrors `CashRequest`'s exactly), `FuelOrder.issue()`/`cancel()`
- **Final destination:** `fuel_fuelorder`, `fuel_fuelorderapproval` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; the shared `CashSystemConfiguration` lookup (`get_or_create_default()`) is itself tenant-scoped (one row per tenant schema); confirmed by test

## 2b. Data model (Phase B — cash + credit only)

### `FuelProvider` (extended)
| Field | Type | Notes |
|---|---|---|
| `default_currency` | choice TZS/USD/ZMW, default TZS | |
| `cached_cash_balance` | Decimal, default 0 | provider's prepaid cash balance |
| `cached_amount_owed` | Decimal, default 0 | credit extended to the tenant by this provider |
| `credit_limit` | Decimal, nullable | enforced on `payment_type='credit'` issuance |
| `allows_credit` | Boolean, default False | gates credit issuance entirely |
| tire fields (`cached_tire_*`, `settlement_medium`) | — | deliberately not added — see `rules.md`'s 2026-08-11 decision |

### `SettlementLedgerEntry` (new)
| Field | Type | Notes |
|---|---|---|
| `provider` | FK → `fuel.FuelProvider`, `PROTECT` | |
| `fuel_order` | FK → `fuel.FuelOrder`, nullable, `SET_NULL` | **real FK**, not Thosmamis's JSON `metadata` blob — deliberate improvement, see `rules.md` |
| `entry_type` | choice: deposit/withdrawal/credit_purchase/credit_repayment/adjustment | |
| `medium` | choice: cash/tire, default cash | kept from the start so a future tire phase is additive, not a reshape |
| `amount_currency` / `currency` | Decimal/Char | |
| `balance_before` / `balance_after` | Decimal, nullable | snapshot of the affected balance around this entry |
| `reference_code` / `description` | Char/Text | |
| `created_by` | FK → `accounts.User`, nullable, `SET_NULL` | |

## 3b. Data-flow maps (Phase B)

### FuelProvider.deposit_cash / repay_credit
- **Source:** `POST /api/v1/fuel/providers/{id}/{deposit-cash|repay-credit}/`
- **Used by:** nothing downstream yet
- **Altered by:** `FuelProvider.deposit_cash()`/`repay_credit()` — locks the provider row (`select_for_update`), optionally locks and debits a `source_branch` via `Branch.has_sufficient_balance`/`update_balance` (Module 8's proven pattern), creates a `SettlementLedgerEntry` and, if a branch was debited, a `BranchTransaction`
- **Final destination:** `fuel_fuelprovider`, `fuel_settlementledgerentry`, `branches_branchtransaction` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by `test_settlement_ledger_isolated_across_tenants`

### FuelOrder.issue() credit/cash accrual
- **Source:** `POST /api/v1/fuel/fuel-orders/{id}/issue/` (Phase A endpoint, extended)
- **Used by:** nothing downstream yet (Phase C's truck fuel ledger would consume `issued` events once built)
- **Altered by:** `FuelOrder.issue()`, wrapped in one `transaction.atomic()` block with a `select_for_update` lock on the provider — a rejected balance check (credit limit exceeded, credit disallowed, insufficient cash) raises before the order's own state changes, so the order stays `approved` rather than landing in a half-issued state
- **Final destination:** `fuel_fuelorder`, `fuel_fuelprovider`, `fuel_settlementledgerentry` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

## 2c. Data model (Phase C — truck fuel ledger)

### `TruckFuelBalance` (new)
| Field | Type | Notes |
|---|---|---|
| `vehicle` | OneToOne → `fleet.Vehicle`, `CASCADE` | one balance per vehicle |
| `current_liters` | Decimal, default 0, **no `MinValueValidator`** | may go negative once Phase D's checkpoint sync lands — see `rules.md` |
| `reset_opening_liters` / `reset_at` / `reset_by` / `reset_notes` | — | baseline metadata from the most recent counter reset |
| `last_transaction_date` | DateTime, nullable | |

### `TruckFuelTransaction` (new)
| Field | Type | Notes |
|---|---|---|
| `vehicle` | FK → `fleet.Vehicle`, `CASCADE` | |
| `transaction_type` | choice: issuance/consumption/adjustment | lowercase, matching this program's convention (Thosmamis uses uppercase) |
| `liters` | Decimal, `MinValueValidator(0.01)` | |
| `fuel_order` | FK → `fuel.FuelOrder`, nullable, `SET_NULL` | set when created via `FuelOrder.issue()` |
| `truck_assignment` | FK → `transportation.TruckAssignment`, nullable, `SET_NULL` | |
| `balance_before` / `balance_after` | Decimal, nullable | computed in `save()`, matches Thosmamis |
| **not ported:** `consumption_checkpoint`, `affects_balance` | — | deferred to Phase D, see `rules.md` |

### `TruckFuelResetLog` (new)
Immutable audit row per reset: `vehicle`, `opening_liters`, `previous_balance`, `reset_at`, `notes`, `created_by`. Matches Thosmamis exactly.

## 3c. Data-flow maps (Phase C)

### FuelOrder.issue() → TruckFuelService.record_issuance()
- **Source:** `FuelOrder.issue()` (Phase A/B endpoint, extended again)
- **Used by:** nothing downstream yet
- **Altered by:** `TruckFuelService.record_issuance()`, called only when the order resolves to a vehicle (`order.vehicle` or `order.truck_assignment.vehicle`) — an office/clearance order with neither creates no truck transaction, matching Thosmamis's own conditional wiring
- **Final destination:** `fuel_truckfueltransaction`, `fuel_truckfuelbalance` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by `test_truck_fuel_isolated_across_tenants`

### TruckFuelBalanceViewSet actions (record-consumption/adjust/reset/recalculate)
- **Source:** `POST /api/v1/fuel/truck-fuel-balances/{id}/{action}/`
- **Used by:** `TruckFuelBalance.recalculate_balance()`/`TruckFuelService.*` — all balance-affecting operations route through `TruckFuelService`, never a direct field write, matching this program's established ledger-mutation-through-a-choke-point pattern
- **Final destination:** `fuel_truckfueltransaction`, `fuel_truckfuelbalance`, `fuel_truckfuelresetlog` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

## 2d. Data model (Phase D, partial — price snapshots + office assets)

### `FuelPriceSnapshot` (new) / `OfficeAsset` (new)
Both match Thosmamis's models field-for-field (see `models/price_snapshot.py`, `models/office_asset.py`). `FuelOrder` gained an `office_asset` FK (nullable, `SET_NULL`) for `order_source='office'` orders — single primary asset only, not Thosmamis's `office_assets` M2M (no evidence multi-asset orders are needed yet). Neither model has any business logic beyond CRUD; `FuelPriceSnapshot` isn't wired into `FuelOrder.save()` as an automatic price source (still manual `unit_price`, per Phase A) — a later refinement, not part of this pass.

**Structured checkpoints (the larger half of Phase D) are deliberately deferred to their own pass** — see `rules.md`'s 2026-08-12 decision entry for the full re-verification this uncovered and what the next session needs to re-check before starting.

## 4. Coupling points for later phases — documented, not built

**Phase D / Module 13 (Inventory) tire-barter:** deferred per `rules.md`'s 2026-08-11 decision — `allocate-from-inventory`/`consume`, `cached_tire_*` fields, `settlement_medium` all wait on Module 13 existing and a confirmation of whether tire-barter should be general/tenant-configurable or stays Kezmak-specific. `medium` on `SettlementLedgerEntry` already has a `tire` choice reserved for this.

**Phase D (structured checkpoints):** shared with Module 4's fuel-checkpoint coupling point, already documented in `docs/gap-closure/modules/04-fleet-transportation/architecture.md` §4 (`trip_lifecycle.py`'s `start_trip()`/`complete_trip()` insertion points). Re-read that section before building — don't rediscover the insertion points independently. Also needs two migrations against Phase C's `TruckFuelTransaction`: add `consumption_checkpoint` (FK to the new `FuelConsumptionCheckpoint`) and `affects_balance` (boolean), then port `TruckFuelService.sync_consumption_checkpoint()`/`record_trip_balance_attribution()` — see `rules.md`'s 2026-08-11 Phase C decision entry.

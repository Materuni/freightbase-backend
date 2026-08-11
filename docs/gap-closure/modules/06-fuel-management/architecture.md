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

## 4. Coupling points for later phases — documented, not built

**Phase B (provider financial accounts) / Module 13 (Inventory):** `allocate-from-inventory` needs a real decision on what "inventory" means here (tire-exchange-for-fuel-value, per the flat file's own note) — confirmed with the business before building, not guessed. `FuelProvider` will need balance fields once this phase starts; none added yet to avoid a half-built financial model with no working operations on it.

**Phase D (structured checkpoints):** shared with Module 4's fuel-checkpoint coupling point, already documented in `docs/gap-closure/modules/04-fleet-transportation/architecture.md` §4 (`trip_lifecycle.py`'s `start_trip()`/`complete_trip()` insertion points). Re-read that section before building — don't rediscover the insertion points independently.

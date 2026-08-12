# Module 6: Fuel Management — Design

## 1. API surface (Phase A)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/fuel/fuel-orders/` | `IsTenantMember` | List/create fuel orders |
| POST | `/api/v1/fuel/fuel-orders/{id}/approve/` | `can_approve_at_level` (inline, level-dependent — same pattern as `CashRequestViewSet.approve`) | Body: `{"liters_approved": "...", "notes": "..."}`. Rejects: not pending (400), not eligible for this level (403) |
| POST | `/api/v1/fuel/fuel-orders/{id}/reject/` | `can_approve_at_level` (inline) | Halts the chain immediately, same as `CashRequest.reject()` |
| POST | `/api/v1/fuel/fuel-orders/{id}/issue/` | `can_manage_fuel_orders` (Owner/Admin/HOD/Finance, mirrors `apps.transportation.permissions.can_manage_trip_financials`'s shape) | Body: `{"liters_issued": "...", "notes": "..."}`. Rejects: not approved (400) |
| POST | `/api/v1/fuel/fuel-orders/{id}/cancel/` | `can_manage_fuel_orders` | Rejects: already issued/cancelled/rejected (400) |
| GET | `/api/v1/fuel/fuel-orders/by-approver/` | `IsTenantMember` | The current user's pending approval queue — mirrors `CashRequestViewSet.by_approver` exactly |
| GET | `/api/v1/fuel/fuel-orders/?trip=<id>` / `?truck_assignment=<id>` | `IsTenantMember` | Lookup-by-trip/assignment via `filterset_fields`, not bespoke actions — matches the existing `FuelOrderViewSet`'s filter style |
| GET | `/api/v1/fuel/fuel-orders/stats/` | `IsTenantMember` | Stats grouped by provider — mirrors `CashRequestViewSet.stats`'s shape |

## 2. State machine

```
pending --(approve, level-aware, requires all levels approved)--> approved
pending --(reject, level-aware)--> rejected
pending/approved --(cancel, can_manage_fuel_orders)--> cancelled
approved --(issue, can_manage_fuel_orders)--> issued
```

Invalid transitions:
- `approve`/`reject` on a non-`pending` order: rejected, 400
- `issue` on a non-`approved` order: rejected, 400
- `cancel` on an `issued` order: rejected, 400 — matches Thosmamis's own `can_be_cancelled()` (`order_status in ['PENDING', 'APPROVED']` only)
- A second `approve`/`reject` call at an already-decided level: rejected via `next_required_level()` returning `None`/mismatch, same guard `CashRequest` already has

## 3. Business rules & validation

- **Reuses `CashSystemConfiguration`/`can_approve_at_level`/`is_eligible_approver` directly, not a fuel-specific config** — confirmed Thosmamis itself does this (`FuelOrder.can_be_approved_by()` imports `apps.cash_management.models.system_config.SystemConfiguration`). One tenant-wide approval policy, not two to keep in sync.
- **`order_status='rejected'` is a real, distinct status** — a deliberate improvement over Thosmamis, whose `FuelOrderApproval.reject()`/`_update_main_fuel_order()` never sets `fo.order_status` on rejection at all, leaving a rejected order's `order_status` stuck at `PENDING` forever (confirmed by reading `_update_main_fuel_order()` directly — only `APPROVED`/`PARTIALLY_APPROVED`/`REJECTED` branches exist, and the `REJECTED` branch only zeroes `liters_approved`, never touches `order_status`). Freightbase sets `order_status='rejected'` explicitly so a UI/report can filter on it directly instead of having to join against `FuelOrderApproval`.
- **`total_cost` computed on save from `liters_issued` if set, else `liters_requested`, times `unit_price`** — matches Thosmamis's `estimated_cost`/`actual_cost` dual-field intent, collapsed into Freightbase's existing single `total_cost` field (already present, no `FuelPriceSnapshot` to complicate it this phase).
- **`order_number` is concurrency-safe, unlike Thosmamis's own `generate_order_number()`** (no locking — confirmed by reading it directly, same class of bug already found and fixed for `Invoice.generate_invoice_number()` in Module 5). Fixed here from the start rather than ported broken.

## 4. Permission matrix

| Action | Owner/Admin/HOD/Finance (via `can_approve_at_level`) | Requester (self) | Other member |
|---|---|---|---|
| Create fuel order | — | ✅ | ✅ |
| Approve/reject at level N | ✅ (if eligible for that level) | ❌ (unless also eligible) | ❌ |
| Issue/cancel | ✅ (`can_manage_fuel_orders`) | ❌ | ❌ |
| View/list/stats | ✅ | ✅ | ✅ |

## 5. Edge cases & error handling

- **Two-level config, level-1 approver tries to approve twice:** `next_required_level()` returns `2` after the first decision; a second call at "level 1" (implicit — the endpoint always targets `next_required_level()`) transparently becomes a level-2 decision, gated by level-2 eligibility — matches `CashRequest`'s exact behavior, no special-casing needed.
- **Deleting a `FuelProvider`/`FuelStation` referenced by an order:** `provider` is `PROTECT` (matches Thosmamis — an order must always have a real provider to reconcile against), `station` is `SET_NULL` (optional, matches Thosmamis).

## 1b. API surface (Phase B — cash + credit only)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| POST | `/api/v1/fuel/providers/{id}/deposit-cash/` | `can_manage_fuel_orders` | Body: `{"amount": "...", "currency": "...", "source_branch": "<uuid, optional>", "reference_code": "...", "notes": "..."}`. Rejects: amount ≤ 0 (400), unknown branch (400), insufficient branch balance (400) |
| POST | `/api/v1/fuel/providers/{id}/repay-credit/` | `can_manage_fuel_orders` | Same body shape. Rejects: amount ≤ 0 (400), amount > `cached_amount_owed` (400), insufficient branch balance if `source_branch` given (400) |
| GET | `/api/v1/fuel/providers/balances/` | `IsTenantMember` | Per-provider cash + credit columns only (no tire columns yet) |
| GET/list only | `/api/v1/fuel/settlement-ledger-entries/` | `IsTenantMember` | Read-only — entries are created internally by the two actions above and by `FuelOrder.issue()`, never via direct create, matching this program's audit-trail-record pattern (e.g. `LoanPayment`/`DeductionPayment` in Module 5) |

`FuelOrder.issue()` (Phase A endpoint) now also enforces, inside the same transaction: `payment_type='credit'` → provider must have `allows_credit=True` and `cached_amount_owed + actual_cost` must not exceed `credit_limit` (if set); `payment_type='deposit'` → `cached_cash_balance` must cover `actual_cost`. Either failure raises before the order's own state changes (order stays `approved`, 400 returned).

## 1c. API surface (Phase C — truck fuel ledger)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET | `/api/v1/fuel/truck-fuel-balances/` | `IsTenantMember` | List/filter (`?vehicle=<id>`) |
| POST | `/api/v1/fuel/truck-fuel-balances/{id}/record-consumption/` | `IsTenantMember` | Body: `{"liters": "...", "truck_assignment": "<id, optional>", "odometer_reading": "...", "consumption_location": "...", "notes": "..."}`. Rejects: liters ≤ 0 (400), insufficient balance (400) |
| POST | `/api/v1/fuel/truck-fuel-balances/{id}/adjust/` | `can_manage_fuel_orders` | Body: `{"liters": "... (signed)", "notes": "required", ...}`. Rejects: zero liters (400), notes missing (400), result negative (400) |
| POST | `/api/v1/fuel/truck-fuel-balances/{id}/reset/` | `can_manage_fuel_orders` | Body: `{"opening_liters": "...", "notes": "..."}`. Logs a `TruckFuelResetLog` row, sets the new baseline |
| POST | `/api/v1/fuel/truck-fuel-balances/{id}/recalculate/` | `IsTenantMember` | Rebuilds `current_liters` from the ledger — a data-integrity tool, not privileged |
| GET | `/api/v1/fuel/truck-fuel-balances/{id}/statistics/` | `IsTenantMember` | Totals issued/consumed/adjusted, net fuel, transaction count |
| GET | `/api/v1/fuel/truck-fuel-balances/{id}/statement/?date_from=&date_to=` | `IsTenantMember` | Bank-statement style running balance |
| GET | `/api/v1/fuel/truck-fuel-transactions/` | `IsTenantMember` | Read-only ledger, `filterset_fields=["vehicle","transaction_type","truck_assignment","fuel_order"]` |

Consumption recording is open to any tenant member (matches Thosmamis's own `IsAuthenticated`-only gate — drivers/dispatchers realistically report consumption); adjustment and reset are gated behind `can_manage_fuel_orders` (Owner/Admin/HOD/Finance) as a deliberate tightening, matching this module's established pattern of narrowing Thosmamis's permissive endpoints to a real role gate.

## 6. Reused patterns

- Multi-level approval: `apps.cash.CashSystemConfiguration` + `can_approve_at_level`/`is_eligible_approver` (`apps.cash.permissions`), imported directly — do not build a parallel `FuelSystemConfiguration`.
- Concurrency-safe sequential numbering: `ClearanceFile._next_file_number()`/`Invoice._next_invoice_number()`'s `select_for_update` + retry-on-`IntegrityError` pattern, for `FuelOrder._next_order_number()`.
- Role gate for issue/cancel: same shape as `apps.transportation.permissions.can_manage_trip_financials` (Owner/Admin/HOD/Finance) — do not invent a new "fuel manager" role.

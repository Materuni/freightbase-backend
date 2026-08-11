# Module 6: Fuel Management — Module-Specific Rules

## Sequencing rules specific to this module

Do not begin Phase B (provider financial accounts) without an explicit business answer on what `allocate-from-inventory`/`consume`/`deposit-cash`/`repay-credit` mean operationally. This is a genuine blocker, not a deferral of convenience — guessing at real money/inventory-movement semantics is worse than not building the feature, per the program-wide `RULES.md`'s standing guidance on financial business logic. Phase C and D can, in principle, proceed independently of Phase B if picked up out of order, but re-verify their own dependencies fresh at that point rather than assuming this doc's snapshot is still current.

## Decision: reused `apps.cash.CashSystemConfiguration` directly, no `FuelSystemConfiguration`

Thosmamis's own `FuelOrder`/`FuelOrderApproval` import `apps.cash_management.models.system_config.SystemConfiguration` directly — confirmed by reading `can_be_approved_by()`/`approve()`/`FuelOrderApproval.approve()`, all of which reference the same shared config Thosmamis's cash-request module uses. Freightbase's Module 8 already built this exact mechanism (`CashSystemConfiguration`, `can_approve_at_level`, `is_eligible_approver`) — reused directly via cross-app import rather than duplicated. One tenant-wide approval policy for both cash and fuel, matching Thosmamis's own real design, not a Freightbase invention.

## Decision: `order_status='rejected'` is a real, distinct status — fixing a gap in Thosmamis's own code

Thosmamis's `FuelOrderApproval._update_main_fuel_order()` only handles `APPROVED`/`PARTIALLY_APPROVED`/`REJECTED` approval-status branches, but the `REJECTED` branch only zeroes `fo.liters_approved` — it never sets `fo.order_status`. A rejected fuel order's `order_status` stays `PENDING` forever in Thosmamis; the only observable trace of rejection is a `FuelOrderApproval` row with `approval_status='REJECTED'`, which `can_be_approved()`/`can_be_rejected()` check via `has_rejected_fuel_approval()` rather than via `order_status` itself. Confirmed by reading `_update_main_fuel_order()` directly, not assumed. Freightbase adds `rejected` to `FuelOrder.ORDER_STATUS` and sets it explicitly on rejection — a real, filterable status a UI/report can use directly, fixing the gap rather than porting it.

## Decision: concurrency-safe `order_number`, unlike Thosmamis's own `generate_order_number()`

Same class of bug already found and fixed for `Invoice.generate_invoice_number()` (Module 5) and originally avoided from the start for `ClearanceFile`/`CashRequest`: Thosmamis's `FuelOrder.generate_order_number()` has no locking at all. Built with the established `select_for_update`-then-allocate pattern from the start here, not retrofitted after a bug report.

## Tenant-configuration decisions already made for this module

- Currency set is TZS/USD/ZMW, the same fixed set used everywhere else in this program.
- Approval policy is the same tenant-wide `CashSystemConfiguration` used by Module 8 — not a separate, independently-configurable fuel approval policy.

## Exceptions to the default testing/verification rules

None. `FuelOrder._next_order_number()` gets the same concurrency test every other sequential-numbering allocator in this program has.

# Module 8: Cash Management

**Status:** 🟢 Near-complete
**Owner:** _unassigned_
**Thosmamis reference:** `apps/cash_management/models/{cash_request.py, bulk_payment.py, container_deposit.py, container_deposit_status_history.py, deposit_rollover.py, deposit_status.py, request_approval.py, service_provider.py, shipping_line.py, system_config.py}`
**Freightbase location:** `apps/cash/models/{request.py, container_deposit.py, lookups.py}`

## Current state in Freightbase

`CashRequest` (amount requested/approved/paid, urgency, preferred payment method, approval status, notes) and `ContainerDeposit` (linked 1:1 to a cash request, size, status, refund tracking) are present and closely track Thosmamis's fields. `lookups.py` already provides `ServiceProvider` and `ShippingLine` catalogs plus a `RequestCategory` that Thosmamis doesn't appear to have as a separate model — a reasonable improvement.

The clearest remaining gap is **`SystemConfiguration`** — Thosmamis's configurable approval-chain settings (levels, approver roles, per-level max amounts, payment processor role, default currency). This is exactly the kind of thing that should already be tenant-scoped configuration in Freightbase (each tenant sets its own approval thresholds) — it's a natural fit for the multi-tenant model, not a hardcoded-era workaround like some other modules' gaps.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Approval configuration | `SystemConfiguration`: approval_levels, first/second-level approver role + max amount, payment_processor_role, default_currency | None — approval logic presumably hardcoded or simplified in current `CashRequest.approval_status` flow | P0 — this should be **tenant-scoped config**, a good first case for "configurable per tenant" done right |
| Bulk payment | `bulk_payment.py`: pay multiple cash requests in one transaction | Not confirmed present — verify | P1 |
| Container deposit status history | `container_deposit_status_history.py`: audit trail of status changes | Not confirmed — `ContainerDeposit` has `deposit_status` but no visible history table | P2 |
| Deposit rollover | `DepositRollOver`: carrying a deposit forward instead of refunding | None | P2 |
| Deposit status catalog | `deposit_status.py` | `DEPOSIT_STATUS` appears to be inline choices — check if tenant-catalog is warranted or fine as-is | P2 |
| Request approval detail | `request_approval.py` — likely a per-level approval record (mirrors the multi-level system_config) | `CashRequest` has a single `approval_status`/`approved_at`/`approval_notes` — no per-level approval records | P1 (depends on `SystemConfiguration` decision below) |

## Tenant-configuration decisions

- [ ] **Port `SystemConfiguration` as a tenant-scoped singleton.** This is the clearest example in the whole codebase of a Thosmamis setting that should become genuinely per-tenant rather than copied as a fixed value — different tenants will have different approval thresholds and role mappings. Build it as a `apps.cash` model (tenant schema), one row per tenant, with sane defaults created at tenant provisioning time.
- [ ] Decide whether approval-level roles reference the role-archetype system from Module 1 (recommended) once that's built, rather than a free-text role string as Thosmamis has it.

## Implementation checklist

- [ ] `CashSystemConfiguration` model (tenant-scoped): approval_levels, approver roles/max-amounts per level, payment_processor_role, default_currency
- [ ] Seed a default config row on tenant provisioning (extend `provision_tenant` or `seed_demo` command)
- [ ] `RequestApproval` model: per-level approval record (level, approver, status, notes, timestamp) so multi-level approval has an audit trail, not just a single final status field
- [ ] Wire `CashRequest` approval flow to read from `CashSystemConfiguration` (level count, thresholds) rather than any hardcoded logic
- [ ] `BulkPayment` model + endpoint if not already present — verify first
- [ ] `ContainerDepositStatusHistory` for audit trail
- [ ] `DepositRollOver` model
- [ ] Tests: multi-level approval respecting configured thresholds and roles, bulk payment totals, deposit status history correctness

## Acceptance criteria
- [ ] Two tenants with different approval-level configurations both enforce their own rules correctly from the same codebase
- [ ] A cash request's full approval trail (who approved what level, when) is auditable

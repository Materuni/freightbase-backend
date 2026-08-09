# Module 8: Cash Management

**Status:** 🟢 CRUD/approval-shell near-complete, but **the module's actual core function — validating and moving real money — does not exist yet.** This is a central-hub module, not a peer module; treat it accordingly.
**Owner:** _unassigned_
**Thosmamis reference:** `apps/cash_management/{models/{cash_request.py, bulk_payment.py, container_deposit.py, container_deposit_status_history.py, deposit_rollover.py, deposit_status.py, request_approval.py, service_provider.py, shipping_line.py, system_config.py}, views/{cash_request_views.py, container_deposit_views.py, request_approval_views.py, system_config_views.py}}`
**Freightbase location:** `apps/cash/{models/{request.py, container_deposit.py, lookups.py}, views/{request.py, container_deposit.py, lookups.py}}`
**Verification:** models + views + the actual payment code path read in both repos

## Why this module is more important than "one of thirteen" — read this before triaging by the tracker's status color

`CashRequest` is not a peer of Bond/Letters/Documents in Thosmamis — it's the funding chokepoint the rest of the platform routes through. Its model has direct FKs to `trip`, `clearance_file`, `vehicle`, `service_provider`, and **`branch`**, plus explicit classification flags (`is_office_request`, `is_file_request`, `is_transportation_request`, `is_iou_request`). Every office expense, every clearance-file-related expense, and every trip/vehicle expense in the business becomes a `CashRequest` before any money moves. Module 4's `TransportationExpense` links 1:1 to a `CashRequest` rather than handling its own payment; nothing in the codebase pays for anything without going through this model first.

**The payment path is a real, guarded financial transaction, not a status update.** `CashRequestPaymentView` re-checks the paying branch's balance immediately before processing (an explicit comment calls this out as a race-condition guard against stale UI validation), computes the debit as payment amount *plus* transaction charges, rejects the payment with a structured `INSUFFICIENT_FUNDS` error and a computed `max_payable_amount` if the branch can't cover it, and enforces a role-based payment-method rule (MD can only pay bank-preferred requests) before calling `cash_request.process_payment()`, which debits the branch's balance through the same ledger Module 1 documents.

**Freightbase's equivalent, read directly:**
```python
def record_payment(self, amount):
    self.amount_paid = self.amount_paid + amount
    self.payment_status = "paid" if self.amount_paid >= self.amount_approved else "partially_paid"
    self.save(...)
```
No branch FK on the model. No balance check. No debit. A cash request can be marked "paid" today with no verification that the paying branch — which doesn't exist yet either — actually has the money. The model's own docstring is upfront that this was a deliberate v1 cut ("multi-step approval chains and bulk payment batching are a later-stage feature, not needed for a first working version"), so this isn't a bug, it's a scope decision that now needs to be revisited given how much of the rest of the platform depends on this specific model actually controlling real funds.

The association layer is already in decent shape — `trip` and `clearance_file` FKs exist on `CashRequest` today, so Modules 3 and 4's expense features have something to attach to. What's missing is everything downstream of "the request was approved": the actual money-movement validation. **This is coupled tightly to Module 1's Branch model** — CashRequest cannot validate or debit a balance that doesn't exist — so these two modules should be planned and likely built together, not sequenced as independent tracker rows.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| **Branch-backed fund validation & debit** | Payment view re-validates branch balance immediately before processing, computes debit as amount + transaction charges, rejects with a structured insufficient-funds error, debits the branch through `BranchTransaction` | **Confirmed absent entirely.** No `branch` FK on `CashRequest`, no balance check, `record_payment()` just increments a counter | **P0, above all other items in this module** — blocked on Module 1's Branch model existing; plan the two together |
| Request classification & routing FKs | `vehicle`, `content_type`/`object_id` generic link, `is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request` flags | `trip`/`clearance_file` FKs present; no `vehicle` FK, no classification flags, no generic link | P1 — the flags matter for reporting/filtering (Module 12's dashboards break these out) even once branch debit exists |
| Approval configuration | `SystemConfiguration`: approval_levels, first/second-level approver role + max amount, payment_processor_role, default_currency | None — approval logic presumably hardcoded or simplified in current `CashRequest.approval_status` flow | P0 — this should be **tenant-scoped config**, a good first case for "configurable per tenant" done right |
| Bulk payment | `BulkPaymentView`/`BulkPaymentCancelView` — pay multiple cash requests in one transaction, reversible | **Confirmed absent** — `CashRequestViewSet` has no bulk action | P1 |
| Payment validation | `CashRequestPaymentValidationView` — pre-payment checks (likely balance sufficiency, duplicate-payment guard) | Not present — `record_payment` only checks approval status and amount > 0 | P1 |
| Request cancellation | `CashRequestCancelView` | Not present as a distinct action (verify `internal` manager/status flow covers this) | P2 |
| Filtered list views | `CashRequestByStatusView`/`ByUserView`/`ByTypeView`, `CashRequestStatsView`, `CashRequestAdminManagementView` | Covered by `filterset_fields`/`search_fields` on the standard viewset — functionally similar, just via query params instead of dedicated endpoints; `CashRequestStatsView`'s aggregate stats are **not** replicated anywhere | P2 (stats view: P1 — this is real reporting value, not boilerplate) |
| Container deposit status history | `container_deposit_status_history.py`: audit trail of status changes | Not confirmed — `ContainerDeposit` has `deposit_status` but no visible history table | P2 |
| Deposit rollover | `DepositRollOver`: carrying a deposit forward instead of refunding | None | P2 |
| Deposit status catalog | `DepositStatusListView` + `deposit_status.py` | `DEPOSIT_STATUS` appears to be inline choices — check if tenant-catalog is warranted or fine as-is | P2 |
| **Multi-step request approval** | `RequestApproval` model + 4 dedicated views (list/create, action, by-request, by-approver) — genuine per-level approval records | **Confirmed single-step**: `CashRequestViewSet.approve` is one flat owner/admin check, no per-level records, no way to express a 2-approver chain for larger amounts | **P0** — confirmed by reading the live action code, not inferred |

## Tenant-configuration decisions

- [ ] **Port `SystemConfiguration` as a tenant-scoped singleton.** This is the clearest example in the whole codebase of a Thosmamis setting that should become genuinely per-tenant rather than copied as a fixed value — different tenants will have different approval thresholds and role mappings. Build it as a `apps.cash` model (tenant schema), one row per tenant, with sane defaults created at tenant provisioning time.
- [ ] Decide whether approval-level roles reference the role-archetype system from Module 1 (recommended) once that's built, rather than a free-text role string as Thosmamis has it.

## Implementation checklist

**Phase 0 — Branch-backed fund validation (P0, do before everything else in this module — depends on Module 1's Branch model)**
- [ ] Add `branch` FK to `CashRequest` (which branch this expense is paid from)
- [ ] Add `vehicle` FK, and `is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request` classification flags
- [ ] Rework `record_payment` (or introduce a dedicated `process_payment` matching Thosmamis's naming) to: re-validate the paying branch's balance immediately before debiting, compute the debit as amount + transaction charges, reject with a structured insufficient-funds response (mirror Thosmamis's `error_code`/`available_amount`/`max_payable_amount` shape so the frontend can show a useful error), and debit the branch through Module 1's `BranchTransaction` ledger on success
- [ ] Port the role-based payment-method rule (MD can only pay bank-preferred requests) using Module 1 Phase A's role layer
- [ ] Tests: payment rejected when branch balance is insufficient (including the race-condition case — two concurrent payment attempts against the same branch shouldn't both succeed past the balance), branch balance is correctly debited on success, transaction charges are included in the debit, cross-tenant isolation for branch balances specifically

**Phase A — Multi-level approval (P0)**
- [ ] `CashSystemConfiguration` model (tenant-scoped): approval_levels, approver roles/max-amounts per level, payment_processor_role, default_currency
- [ ] Seed a default config row on tenant provisioning (extend `provision_tenant` or `seed_demo` command)
- [ ] `RequestApproval` model: per-level approval record (level, approver, status, notes, timestamp)
- [ ] Rework `CashRequestViewSet.approve` from a single flat check into a level-aware action reading from `CashSystemConfiguration` — this replaces the current `_is_admin(request)` gate, not just adds to it
- [ ] `by-approver` equivalent list view (an approver's pending queue)
- [ ] Tests: multi-level approval respecting configured thresholds and roles, single-level tenants still work unchanged (don't regress the simple case)

**Phase B — Payments & bulk operations**
- [ ] `CashRequestPaymentValidationView`-equivalent pre-payment check, wired into `record_payment`
- [ ] `BulkPaymentView`/`BulkPaymentCancelView`-equivalent
- [ ] `CashRequestStatsView`-equivalent aggregate endpoint
- [ ] Tests: bulk payment totals correctness, validation rejects invalid payment attempts

**Phase C — Deposit depth**
- [ ] `ContainerDepositStatusHistory` for audit trail
- [ ] `DepositRollOver` model
- [ ] Tests: deposit status history correctness, rollover flow

## Acceptance criteria
- [ ] **A cash request cannot be marked paid without a verified, sufficient branch balance, and that branch's balance is correctly and atomically debited when it is** — this is the module's actual core function and the first thing to verify, before approval-chain or reporting polish
- [ ] Two tenants with different approval-level configurations both enforce their own rules correctly from the same codebase, and the existing single-approver behavior still works for tenants that don't need multi-level
- [ ] A cash request's full approval trail (who approved what level, when) is auditable
- [ ] Bulk payment and its cancellation both work and are covered by tests

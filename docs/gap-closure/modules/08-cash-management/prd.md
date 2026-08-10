# Module 8: Cash Management — PRD

**Status:** 🟢 All phases (0, A, B, C) complete — every acceptance criterion below is checked and every phase has cleared `RULES.md` §3's gate.
**Last verified against live code:** 2026-08-09, deep audit pass (models + views + the actual payment code path read in both repos); all phases implemented same day

## 1. Why this module matters

`CashRequest` is not a peer of Bond/Letters/Documents — it's the funding chokepoint the rest of the platform routes through. Every office expense, every clearance-file-related expense, and every trip/vehicle expense in the business becomes a `CashRequest` before any money moves. Thosmamis's `CashRequest` has direct FKs to `trip`, `clearance_file`, `vehicle`, `service_provider`, and **`branch`**, plus explicit classification flags (`is_office_request`/`is_file_request`/`is_transportation_request`/`is_iou_request`). Module 4's `TransportationExpense` links 1:1 to a `CashRequest` rather than handling its own payment — nothing in the codebase pays for anything without going through this model first.

The payment path in Thosmamis is a real, guarded financial transaction, not a status update: `CashRequestPaymentView` re-checks the paying branch's balance immediately before processing (explicitly commented as a race-condition guard against stale UI validation), computes the debit as payment amount plus transaction charges, rejects with a structured `INSUFFICIENT_FUNDS` error and computed `max_payable_amount` if the branch can't cover it, enforces a role-based payment-method rule (MD can only pay bank-preferred requests), then debits the branch's balance through the ledger.

Freightbase's equivalent, read directly:

```python
def record_payment(self, amount):
    self.amount_paid = self.amount_paid + amount
    self.payment_status = "paid" if self.amount_paid >= self.amount_approved else "partially_paid"
    self.save(...)
```

No branch FK. No balance check. No debit. A cash request can be marked "paid" today with no verification that the paying branch — which doesn't exist yet either — actually has the money. This was a deliberate v1 scope cut per the model's own docstring, not a bug, but it now needs revisiting given how much of the platform depends on this model actually controlling real funds.

**This module is coupled tightly to Module 1's Branch model** — CashRequest cannot validate or debit a balance that doesn't exist. Plan and build the two together; do not sequence as independent tracker rows.

## 2. Scope

**In scope for this round of work:**
- Branch-backed fund validation & debit on payment (Phase 0 — the module's actual core function)
- Request classification & routing FKs (`vehicle`, classification flags)
- Tenant-scoped approval configuration (`CashSystemConfiguration`)
- Multi-level `RequestApproval` model and level-aware approval flow
- Payment validation, bulk payment + cancellation, aggregate stats endpoint
- Deposit depth: status history, rollover

**Explicitly out of scope for this round:**
- Deposit status catalog as a tenant-configurable list — current inline choices are acceptable unless a concrete need for tenant customization surfaces
- Anything requiring Module 1's Branch model to not yet exist — Phase 0 here is blocked until Module 1 Phase B lands; do not attempt a workaround balance field local to this module

## 3. User stories

- As a branch cashier/MD, I need a cash request payment to be rejected with a clear reason if the branch can't cover it, so that the branch balance never goes negative and I know exactly how much I *can* pay.
- As a Finance HOD, I need multi-level approval thresholds configurable per tenant, so that a $50 office cash request and a $50,000 clearance-file expense don't require the same approval path.
- As an MD, I need to pay multiple approved cash requests in one bulk action, reversibly, so that end-of-day payment runs aren't 30 individual clicks.
- As a finance analyst, I need aggregate cash-request stats (by status, type, user), so that I can see where the company's cash is actually going without exporting raw data first.

## 4. Acceptance criteria

- [x] A cash request cannot be marked paid without a verified, sufficient branch balance, and that branch's balance is correctly and atomically debited when it is — this is the module's core function and the first thing to verify, before approval-chain or reporting polish. (Phase 0, 2026-08-09)
- [x] Two tenants with different approval-level configurations both enforce their own rules correctly from the same codebase, and existing single-approver behavior still works for tenants that don't need multi-level. (Phase A, 2026-08-09)
- [x] A cash request's full approval trail (who approved what level, when) is auditable. (Phase A, 2026-08-09 — `CashRequestSerializer.approvals`, nested `RequestApproval` rows)
- [x] Bulk payment and its cancellation both work and are covered by tests. (Phase B, 2026-08-09 — genuinely debits/credits each request's principal, unlike Thosmamis's own bulk-pay; see `memory.md`)

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| Module 1 (Accounts & Branches) — Branch model + ledger | Cannot validate or debit a balance that doesn't exist | Blocked — see Module 1 `phases.md` Phase B/C |
| Module 1 (Accounts & Branches) — role-permission layer | Role-based payment-method rule, approval-level approver roles | Blocked — see Module 1 `phases.md` Phase A |

| Blocks | Why |
|---|---|
| Module 3 (Operations/Clearance) | Clearance-file expenses route through CashRequest |
| Module 4 (Fleet/Transportation) | `TransportationExpense` pays via a linked CashRequest, not its own payment logic |
| Module 12 (Reports & Analytics) | Dashboards depend on classification flags and the stats endpoint |

## 6. Success metrics

- Zero cash requests marked "paid" in production without a corresponding branch debit recorded in `BranchTransaction`.
- Concurrent payment attempts against the same branch never both succeed past the balance (verified by the concurrency test in `RULES.md` §5, not just manual QA).
- Approval-level configuration differs correctly across at least two tenants in an integration test, proving genuine tenant-scoping rather than a global constant.

# Module 8: Cash Management — Design

## 1. API surface

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/cash-requests/` | `IsAuthenticated, IsTenantMember` | List / create cash requests |
| GET/PATCH | `/api/v1/cash-requests/<id>/` | `IsAuthenticated, IsTenantMember` | Detail / update |
| POST | `/api/v1/cash-requests/<id>/approve/` | Level-aware — see state machine below | Act on the request's current approval level |
| POST | `/api/v1/cash-requests/<id>/reject/` | Level-aware | Reject at current level, halts the chain |
| POST | `/api/v1/cash-requests/<id>/pay/` | `payment_processor_role`-gated (e.g. MD) | Validate branch balance, debit, mark paid |
| POST | `/api/v1/cash-requests/<id>/cancel/` | `IsAuthenticated, IsTenantMember` (owner or admin) | Cancel a request not yet paid |
| GET | `/api/v1/cash-requests/by-approver/` | `IsAuthenticated` | Current user's pending approval queue |
| GET | `/api/v1/cash-requests/stats/` | `IsAuthenticated, IsTenantMember` | Aggregate stats by status/type/user |
| POST | `/api/v1/cash-requests/bulk-pay/` | `payment_processor_role`-gated | Pay multiple approved requests in one transaction |
| POST | `/api/v1/cash-requests/bulk-pay/<batch_id>/cancel/` | `payment_processor_role`-gated | Reverse a bulk payment batch |
| GET/PATCH | `/api/v1/cash-config/` | `IsMDorHOD`-equivalent | Tenant's `CashSystemConfiguration` singleton |
| GET | `/api/v1/container-deposits/<id>/history/` | `IsAuthenticated, IsTenantMember` | Status change audit trail |
| POST | `/api/v1/container-deposits/<id>/rollover/` | `IsAuthenticated, IsTenantMember` | Roll a deposit forward |

## 2. State machines

### CashRequest approval_status (multi-level)

```
(created) --> Pending (level 1)
Pending (level N) --(approve, approver eligible for level N)--> Pending (level N+1)   [if N < configured levels]
Pending (level N) --(approve, approver eligible for level N)--> Approved              [if N == configured levels]
Pending (level N) --(reject, approver eligible for level N)--> Rejected
Approved --(pay, payment_processor_role, branch balance sufficient)--> Paid / Partially Paid
Approved --(pay, branch balance insufficient)--> Approved (unchanged, structured error returned)
Approved --(cancel, before any payment)--> Canceled
```

Invalid transitions and their rejection behavior:
- Approve/reject by a user not eligible for the current level: 403, not a silent no-op.
- Pay a request not in `Approved`/`Partially Paid`: 400, "Cash request is not approved for payment."
- Pay with insufficient branch balance: 400, structured `INSUFFICIENT_FUNDS` with `error_code`, `available_amount`, `max_payable_amount` — mirrors Thosmamis's shape exactly so the frontend can render a useful message.

## 3. Business rules & validation

- **Fund validation is re-checked immediately before debiting, inside the same locked transaction** — not validated once at approval time and trusted afterward. This is the core fix this module needs; see `architecture.md`'s payment data flow map.
- **Debit amount = payment amount + transaction charges**, not payment amount alone — port this exactly, it's a real Thosmamis behavior, not an approximation.
- **Payment-method role rule**: MD can only pay bank-preferred requests (verify this exact rule with the business before porting verbatim — it may be a Thosmamis-specific policy rather than a universal one; if universal, implement via Module 1's role layer, not a hardcoded MD check).
- **Approval-level configuration is per-tenant**, not a fixed constant — two tenants may have 1-level and 3-level approval respectively from the same code.
- **A rejected request at any level halts the chain** — it does not silently skip to the next level or require all levels to individually reject.

## 4. Permission matrix

| Action | Owner/Admin | Configured approver (level N) | Payment processor role | Regular staff | Other tenant |
|---|---|---|---|---|---|
| Create cash request | ✅ | ✅ | ✅ | ✅ | ❌ |
| Approve/reject at level N | ❌ (unless also configured approver) | ✅ | — | ❌ | ❌ |
| Pay / bulk-pay | ❌ (unless also payment processor) | — | ✅ | ❌ | ❌ |
| View stats | ✅ | ✅ | ✅ | ✅ (own requests) | ❌ |
| Edit `CashSystemConfiguration` | ✅ (MD/HOD-equivalent) | ❌ | ❌ | ❌ | ❌ |

## 5. Edge cases & error handling

- Two concurrent payment attempts against the same branch for different cash requests: the branch-row lock (`select_for_update`) must serialize these, not just the single-cash-request row — a naive lock scoped to `CashRequest` instead of `Branch` would miss this race entirely.
- A request approved under a 2-level config, then the tenant reconfigures to 3-level before payment: define explicitly whether in-flight requests keep their original level count or adopt the new one — recommend keeping original (snapshot the required level count on the request at creation time) to avoid retroactively invalidating an already-fully-approved request.
- Bulk payment where one request in the batch has insufficient branch balance partway through: the whole batch must be atomic — either all succeed or none do, never a partial batch silently short-paying some requests.

## 6. Reused patterns

- **Row-locking + before/after snapshot pattern**: identical to Module 1's `BranchTransaction` approval — don't reinvent, call the same underlying debit helper Module 1 exposes rather than duplicating the locking logic here.
- **Structured insufficient-funds error shape** (`error_code`/`available_amount`/`max_payable_amount`) should become a shared error-response helper, since Module 5 (Finance/Payroll) likely needs the identical shape for salary/loan disbursement against branch balances.

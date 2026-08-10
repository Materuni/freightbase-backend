# Module 8: Cash Management — Design

## 1. API surface

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET/POST | `/api/v1/cash-requests/` | `IsAuthenticated, IsTenantMember` | List / create cash requests |
| GET/PATCH | `/api/v1/cash-requests/<id>/` | `IsAuthenticated, IsTenantMember` | Detail / update |
| POST | `/api/v1/cash-requests/<id>/approve/` | Level-aware — see state machine below | Act on the request's current approval level |
| POST | `/api/v1/cash-requests/<id>/reject/` | Level-aware | Reject at current level, halts the chain |
| POST | `/api/v1/cash-requests/<id>/pay/` | `can_process_payment` (Finance archetype any method; Owner bank-preferred only) | Validate branch balance, debit, mark paid |
| GET | `/api/v1/cash-requests/<id>/validate-payment/` | `IsAuthenticated, IsTenantMember` | Advisory pre-check (no mutation) — would a payment with these params succeed right now |
| POST | `/api/v1/cash-requests/<id>/cancel/` | `can_process_payment` (**corrected 2026-08-09** — this doc previously said "cancel a request not yet paid," owner/admin-gated; the real Thosmamis endpoint it's ported from does the opposite: it reverses an *already-paid* request, gated the same as paying — see `memory.md`) | Reverse this request's payment, crediting the branch back |
| GET | `/api/v1/cash-requests/by-approver/` | `IsAuthenticated` | Current user's pending approval queue |
| GET | `/api/v1/cash-requests/stats/` | `IsAuthenticated, IsTenantMember` | Aggregate stats — adapted to Freightbase's four classification flags, not Thosmamis's single `request_type` field (see `memory.md`) |
| POST | `/api/v1/cash-requests/bulk-pay/` | `can_process_payment` | Pay multiple approved requests from one branch, atomically — genuinely debits each request's principal (Thosmamis's own bulk-pay never does this; see `memory.md`'s 2026-08-09 finding) |
| POST | `/api/v1/cash-requests/bulk-pay/<batch_id>/cancel/` | `can_process_payment` | Reverse a bulk payment batch — genuinely reversible, since the forward path genuinely created something to reverse |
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

- **Fund validation is re-checked immediately before debiting, inside a row lock (`select_for_update`) on the Branch** — not validated once at approval time and trusted afterward, and not just wrapped in `atomic()` the way Thosmamis actually does it. Reuse Module 1's `Branch.update_balance()` (already lock-safe when the caller locks first, exactly as Module 1's own approval view does) rather than reimplementing the balance write here. See `architecture.md`'s payment data flow map — its 2026-08-09 correction explains why this is a fix, not a straight port: Thosmamis's own live code has no row lock in this path at all.
- **Debit amount = payment amount + transaction charges**, not payment amount alone — port this exactly, it's a real Thosmamis behavior, not an approximation.
- **The branch a payment draws from is named explicitly on the payment request**, not auto-selected. Thosmamis sets `CashRequest.branch` to the payer's `get_primary_branch()` — literally "first authorized branch," not a deliberate choice — which is fine only because Thosmamis's cashiers are apparently each authorized on exactly one branch in practice; Freightbase has no such guarantee (a user can legitimately manage several branches — see Module 1's `get_accessible_branches()`), so silently picking one would be exactly the kind of implicit behavior `RULES.md` exists to catch before it ships. Validate the named branch via `user.can_operate_in_branch(branch)`.
- **Payment-method role rule (open — needs a business answer, not yet confirmed)**: Thosmamis's exact rule, read directly from `User.can_process_payments()`: Finance archetype / cashier / superuser may pay any request by any method; MD may pay **only** when `CashRequest.preferred_payment_method == 'BANK'`. Two open questions before porting: (1) is this MD-specific restriction a real business policy Kezmak wants enforced platform-wide, or a Thosmamis-specific quirk that shouldn't carry over to every tenant? (2) Freightbase's role-archetype set collapsed Thosmamis's job titles into `owner`/`hod`/`finance` — MD's closest analogue is the `owner` role (see Module 1 `design.md` §4), so if this rule is kept, it becomes "Owner may pay only bank-preferred requests, unless also Finance archetype." Confirm with the business before implementing this specific check; the rest of the payment logic (branch-lock fix, debit=amount+charges) doesn't depend on the answer and can proceed either way.
- **Approval-level configuration is per-tenant**, not a fixed constant — two tenants may have 1-level and 3-level approval respectively from the same code.
- **A rejected request at any level halts the chain** — it does not silently skip to the next level or require all levels to individually reject.

## 3a. Phase 0 implementation (2026-08-09)

- `CashRequest.process_payment()` (model method, matching Thosmamis's naming/placement) does the real work; `CashRequestViewSet.pay` (`POST /cash-requests/<id>/pay/`) is thin — permission check, branch/payment_method/amount validation, then delegates. `record_payment()` (the old, unchecked placeholder) is deleted, not deprecated.
- Branch is named explicitly in the payment request body (`branch` field), validated against `user.can_operate_in_branch(branch)` — not auto-selected from the payer's "first authorized branch" the way Thosmamis does it (see `architecture.md`'s data flow map correction).
- `can_process_payment(request, cash_request)` (`apps/cash/permissions.py`) mirrors Thosmamis's `User.can_process_payments()`: Finance archetype / platform admin → any method; Owner role → only `preferred_payment_method == 'bank'` requests (confirmed with the business 2026-08-09). This is independent of, and doesn't substitute for, the branch-authorization check above — a Finance-archetype user still needs `can_operate_in_branch()` to pass for the specific branch named.
- CASH/MOBILE debit `Branch.balance_<currency>` via a `BranchTransaction(transaction_type='expense')`; BANK/CHEQUE create `transaction_type='external_payment'` with `balance_before`/`balance_after` left `None` (no branch debit) — matches Thosmamis's split exactly.
- The `BranchTransaction` created is linked back to the `CashRequest` via the generic `source` relation added to Module 1's model this same session (see Module 1's `memory.md` Phase C addendum) — `source_content_type`/`source_object_id`, not a direct FK, so Module 1 doesn't have to import `apps.cash`.
- `InsufficientBalance` (Module 1's exception) now carries `.available`/`.required` from the locked read that raised it, so `CashRequestViewSet.pay` can build the `error_code`/`available_amount`/`max_payable_amount` response without a second, potentially-stale query.

## 3b. Phase A implementation (2026-08-09)

- `RequestApproval` rows are created at decision time (status already `approved`/`rejected`), not created `Pending` and mutated later like Thosmamis's version — simpler, and there's no intermediate state a single HTTP call needs to represent.
- `CashRequest.next_required_level()` is the single source of truth for "what needs deciding next" — both `approve`/`reject` and the `by-approver` queue call it, so there's exactly one place that logic can go wrong, not two that could drift apart.
- `can_approve_at_level(request, config, level)` (`apps/cash/permissions.py`) is genuinely enforced against `CashSystemConfiguration`'s per-level role — see `memory.md`'s 2026-08-09 finding for why this specifically corrects rather than ports Thosmamis's behavior.
- `approve()`/`reject()` model methods (used directly by `seed_demo` and tests) are thin wrappers over `record_approval_decision()` that resolve `next_required_level()` themselves — so existing single-level call sites (`cr.approve(user, amount=...)`) kept working unchanged through this rework, and also now work correctly for two-level tenants if called once per level.

## 3c. Phase B implementation (2026-08-09)

- `BulkPaymentBatch.pay()`/`.cancel()` are model-level orchestration (matching where `process_payment()`/`cancel_payment()` already live) that call those same per-request methods in a loop, inside one outer `transaction.atomic()` — not a reimplementation of the debit/credit logic. This is what makes "all-or-nothing" fall out for free rather than needing its own careful re-proving: any exception anywhere in the loop unwinds the whole outer transaction.
- `reversed_by` (new field on Module 1's `BranchTransaction`, added this phase) is the guard against double-reversal — a second `cancel` call finds no unreversed transactions left and raises cleanly, rather than crediting the branch twice.
- `/bulk-payment-batches/<id>/cancel/` is a dedicated resource, not nested under `cash-requests` the way this doc originally sketched (`/cash-requests/bulk-pay/<batch_id>/cancel/`) — a batch id isn't a cash-request id, so it doesn't fit that resource's router the way its other detail routes do.
- `validate-payment` is advisory only by construction — it can't replace the locked check inside `process_payment()`, since the branch balance can change between the GET and a later POST. It exists to let a client avoid an *obviously* doomed payment attempt, not to guarantee one will succeed.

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

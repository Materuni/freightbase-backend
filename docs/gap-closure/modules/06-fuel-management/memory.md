# Module 6: Fuel Management — Memory Log

---

### 2026-08-11 — Phase B unblocked: the "genuine blocker" was under-researched, not actually unresolvable

**Who/what:** Cowork session, prompted by the user asking what the pending business decision actually was before deciding it.

**What was found:** The Phase A pass had logged Phase B as blocked on "an explicit business answer on what `allocate-from-inventory`/`consume`/`deposit-cash`/`repay-credit` mean operationally" without reading the code that actually defines them. A direct read of `thosmamis_backend`'s `apps/fuel_management/services/ledger.py` (`SettlementLedgerService`) and `services/fuel_order_service.py` (`FuelOrderService.issue()`) shows all four actions fully specified, not ambiguous: `deposit-cash`/`repay-credit` move a provider's cash/credit balance, optionally debiting a branch via the same `Branch.update_balance`/`BranchTransaction` pattern Modules 5/8 already use; `cached_amount_owed` accrues automatically when a `FuelOrder` is issued with `payment_type='credit'`, checked against `credit_limit`; `allocate-from-inventory`/`consume` move tires between the warehouse and a provider's tire balance — a real barter arrangement, but one specific to Kezmak's own tire inventory business and coupled to Module 13 (not started).

**Decision (human, via AskUserQuestion):** Ship Phase B as cash + credit only. Tire-barter is deferred until Module 13 exists and it's confirmed whether the mechanic should be general/tenant-configurable or stays Kezmak-specific — not re-logged as a blocker, since the mechanics are now fully documented in `rules.md` for whoever picks it up. `phases.md`/`prd.md`/`rules.md` updated to reflect the narrowed, now-buildable Phase B scope.

**Lesson for future sessions:** "Needs a business decision" should mean "the mechanics are read and understood, and the remaining question is genuinely a human call" — not a reason to skip reading the reference implementation. Confirmed via `git log`: no drift since Phase A's re-verification, this was a documentation-quality gap in that pass, not new information.

---

### 2026-08-11 — Scaffold + Phase A: fuel order lifecycle

**Who/what:** agent session, continuing the master build order directly after Module 1 Phase E. Scaffolded from the flat file (`docs/gap-closure/modules/06-fuel-management.md`, left in place) into this six-file structure.

**What was checked:** Confirmed `thosmamis_backend` is still the correct repo (`git remote -v`). Read `apps/fuel_management/models/fuel_order.py` (551 lines) and `fuel_order_approval.py` (148 lines) in full. Read Freightbase's existing `apps/fuel` state directly (`models/{fuel_order,provider,station}.py`, `views/*`, `serializers/*`) — matches the flat file's own characterization exactly (bare CRUD, no custom actions), no drift to correct. Read `apps/cash/models/{system_config,request_approval,request}.py` and `apps/cash/permissions.py`/`views/request.py` in full to confirm the exact reusable multi-level-approval pattern before assuming it would transfer cleanly.

**What was found:**
- Thosmamis's own `FuelOrder`/`FuelOrderApproval` already reuse `apps.cash_management`'s shared `SystemConfiguration` for fuel approval — not a fuel-specific config. This meant Freightbase's already-built `CashSystemConfiguration`/`can_approve_at_level`/`is_eligible_approver` (Module 8) could be reused directly via cross-app import, with no new config model needed at all — a rare case where reuse was this clean.
- A real, live gap in Thosmamis's own code: `FuelOrderApproval._update_main_fuel_order()` never sets `FuelOrder.order_status` on rejection — a rejected order's `order_status` stays `PENDING` forever, with rejection only visible via a `FuelOrderApproval` row. Confirmed by reading the method directly. Fixed in Freightbase by adding `rejected` as its own `order_status` value.
- `FuelOrder.generate_order_number()` has no locking, same class of concurrency bug already found and fixed for `Invoice.generate_invoice_number()` (Module 5) — built correctly from the start here rather than retrofitted.

**Decisions made:** See `rules.md`'s three "Decision:" sections. Scoped this pass to Phase A (order lifecycle) only — Phase B (provider financial accounts) is a genuine blocker pending a business decision on `allocate-from-inventory`/`consume`/`deposit-cash`/`repay-credit` semantics, not a deferral of convenience. Phases C (truck fuel ledger) and D (checkpoints/settlement/price snapshots/office assets) are real, sizeable pieces of their own, scoped to later passes.

**Next steps / open questions:** Phase B needs the business decision above before it can be built responsibly. Phase C needs `truck_fuel_service.py` read in full when picked up (not done this pass) to confirm exactly how an issued `FuelOrder` drives a truck fuel transaction. Phase D's checkpoint work must be coordinated with Module 4's already-documented coupling point, not built independently.

---
### 2026-08-11 — Phase B implementation: provider financial accounts, cash + credit only

**Who/what:** Cowork session, implementing against the scope the user decided and committed directly to `phases.md`/`rules.md`/`prd.md`/`README.md` (`438dfbb`).

**What was checked:** Re-read `thosmamis_backend`'s `apps/fuel_management/services/ledger.py` (`SettlementLedgerService`, 423 lines), `models/provider.py` (103 lines), and the credit/deposit branches of `services/fuel_order_service.py`'s `issue_fuel()` in full before writing any code, per `RULES.md` §1 — not relying on the prior pass's summary alone.

**What was built:**
- `FuelProvider` extended with `default_currency`, `cached_cash_balance`, `cached_amount_owed`, `credit_limit`, `allows_credit`; `deposit_cash()`/`repay_credit()` model methods, each locking the provider row and, when a `source_branch` is given, reusing `Branch.has_sufficient_balance`/`update_balance` + `BranchTransaction` exactly as Module 8's payment paths do.
- `SettlementLedgerEntry` (new model) — `fuel_order` is a real FK, not Thosmamis's JSON `metadata` blob (deliberate improvement, see `rules.md`); `medium` (cash/tire) kept from the start so a later tire phase is additive.
- `FuelOrder.issue()` (Phase A) extended: `payment_type='credit'` checks `allows_credit`/`credit_limit` and accrues `cached_amount_owed`; `payment_type='deposit'` draws down `cached_cash_balance`, rejecting if insufficient — both inside the same `transaction.atomic()` block as the order's own state change, so a rejected balance check leaves the order at `approved` rather than half-issued.
- `deposit-cash`/`repay-credit` actions and a `balances` report on `FuelProviderViewSet`; read-only `SettlementLedgerEntryViewSet`.
- Migration `0004_fuelprovider_allows_credit_and_more.py` — generated and applied cleanly, no interactive prompts needed (all new fields have safe defaults/nullability).

**What broke and was fixed:** Three already-committed Phase A tests (`test_issue_approved_order`, `test_regular_staff_cannot_issue`, `test_cannot_cancel_issued_order`) called `.issue()` against zero-balance providers — harmless under Phase A's no-balance-check `issue()`, but Phase B's real cash-balance enforcement now rejects them. Fixed by funding the provider's `cached_cash_balance` in those three tests before issuing — a correct adaptation to a real new invariant, not a workaround.

**Tests:** `apps/fuel/tests/test_provider_ledger.py`, 14 new tests (deposit/repay with and without a branch, insufficient-branch-balance rejection, non-manager denial, credit accrual, credit-disallowed rejection, credit-limit enforcement, cash draw-down, insufficient-cash rejection leaving the order untouched, balances report, cross-tenant isolation). Full `apps/fuel` suite: 30 passed (16 Phase A + 14 Phase B). Full repo suite run with `--create-db` (avoiding the lock-exhaustion issue logged below) — passed clean.

**Next steps:** Phase C (truck fuel ledger) needs `truck_fuel_service.py` read in full when picked up — not done this pass.

---

### 2026-08-11 — A process note: test-DB lock exhaustion from session-long `--reuse-db` accumulation

The full-suite run immediately after Phase A's implementation failed with `psycopg2.errors.OutOfMemory: out of shared memory, HINT: max_locks_per_transaction`, cascading into 6 unrelated concurrency tests' teardown (cash, clearance, finance x2, this module) — not a code defect. Root cause: this session ran hundreds of tests across many hours using `--reuse-db`, and every test that calls `make_tenant()` creates a brand-new Postgres schema that's never cleaned up under `--reuse-db` — the test database had accumulated an enormous number of tenant schemas by this point, enough to exhaust Postgres's lock table on a `TRUNCATE ... CASCADE` teardown. Confirmed environmental, not a regression: an isolated rerun of the 6 flagged tests showed their actual assertions all passed ("6 passed, ... 6 errors" — the errors were teardown-only), and a full run with `--create-db` (fresh test database) passed clean at 350/350. Fix: `pytest --create-db` when this recurs, same remedy already documented once earlier this session for a similar anomaly (Module 4 Phase B's `memory.md`).

---

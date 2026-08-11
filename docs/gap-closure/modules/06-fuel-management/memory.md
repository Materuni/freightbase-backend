# Module 6: Fuel Management — Memory Log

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
### 2026-08-11 — A process note: test-DB lock exhaustion from session-long `--reuse-db` accumulation

The full-suite run immediately after Phase A's implementation failed with `psycopg2.errors.OutOfMemory: out of shared memory, HINT: max_locks_per_transaction`, cascading into 6 unrelated concurrency tests' teardown (cash, clearance, finance x2, this module) — not a code defect. Root cause: this session ran hundreds of tests across many hours using `--reuse-db`, and every test that calls `make_tenant()` creates a brand-new Postgres schema that's never cleaned up under `--reuse-db` — the test database had accumulated an enormous number of tenant schemas by this point, enough to exhaust Postgres's lock table on a `TRUNCATE ... CASCADE` teardown. Confirmed environmental, not a regression: an isolated rerun of the 6 flagged tests showed their actual assertions all passed ("6 passed, ... 6 errors" — the errors were teardown-only), and a full run with `--create-db` (fresh test database) passed clean at 350/350. Fix: `pytest --create-db` when this recurs, same remedy already documented once earlier this session for a similar anomaly (Module 4 Phase B's `memory.md`).

---

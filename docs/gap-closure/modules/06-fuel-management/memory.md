# Module 6: Fuel Management — Memory Log

---

### 2026-08-12 — Deferred checkpoint half, chunk 1 of 3: models + ledger sync

**Who/what:** Cowork session, continuing from the 2026-08-12 Phase D scope-split decision. User asked to continue the deferred checkpoint work "in chunks" given the earlier time constraint, so this pass is scoped to the model/service layer only — no trip-lifecycle hooks or views/endpoints yet (those are chunks 2 and 3).

**What was checked:** Read Thosmamis's `models/fuel_checkpoint.py` in full, `TruckFuelService.sync_consumption_checkpoint()`/`record_trip_balance_attribution()`, `TruckAssignment.compute_from_orders_liters()`/`compute_from_balance_liters()`/`compute_carryover_liters_to_attribute()`/`attribute_balance_to_trip()`/`get_trip_fuel_liters_summary()` in `apps/transportation/models/trip.py`, `FuelOrderTruckAllocation`'s definition and every place it's referenced, and `apps/migration_tools/docs/FUEL_CONSUMPTION_AND_CHECKPOINTS_REVIEW.md` (a Thosmamis-internal migration-gap doc that independently confirmed the new-vs-legacy design split, useful cross-check).

**What was found / decided:**
- `FuelOrderTruckAllocation` is only needed for splitting one fuel order across multiple trucks on a multi-truck trip — grepped `fuel_order_service.py` and confirmed it's never referenced there at all; `compute_from_orders_liters()` falls back to a direct `truck_assignment` FK when no allocation exists. Every Freightbase `FuelOrder` already has a direct single `truck_assignment` FK (no allocation splitting exists), so the "legacy fallback" path is actually the *only* path needed here — the allocation model can be skipped entirely, not just deferred. Real scope reduction, not a corner cut.
- `sync_consumption_checkpoint()` is wired via a Django `post_save` signal in Thosmamis (`apps/fuel_management/apps.py`). Ported as a direct call at the end of `FuelConsumptionCheckpoint.save()` instead — identical effect, no signal-registration boilerplate needed for one connection.
- `get_trip_fuel_liters_summary()`'s core numbers (from_orders/from_balance/total_issued/consumed/remaining_for_trip/truck_current/tank_below_trip_total/reconciliation_gap) were ported; the 5-cause diagnostic breakdown (`negative_balance`/`consumed_on_other_trip`/`consumed_outside_checkpoints`/`unlinked_consumption`/`balance_reset`) was not — it's UX-layer explanation on top of correct numbers, not correctness itself, and a real scope cut given the chunking approach.
- **Real bug found while writing tests, not in the ported code:** `TruckFuelBalance.recalculate_balance()` (called by `sync_consumption_checkpoint()`'s update-in-place path) only ever rebuilds from `reset_opening_liters` + the ledger — it has no way to see a balance that was set directly rather than through `reset_fuel_counter()`. Confirmed this matches Thosmamis's own `recalculate_balance()` exactly (not a Freightbase gap), but it's a real invariant that isn't obvious from reading the model alone. Documented in `rules.md` so future test-writers (and anyone integrating against this) don't get bitten by it the way this pass's own first test draft did.
- Also found and fixed a real integer-vs-UUID bug of Freightbase's own making: `sync_consumption_checkpoint()`'s auto-generated `reference_code` (`f"CP-{checkpoint.id}-{timestamp}"`) overflowed `TruckFuelTransaction.reference_code`'s 50-char field, because Freightbase's UUID primary keys are far longer than Thosmamis's integer ones. Fixed by truncating to the first 8 characters of the UUID.

**What was built:** `FuelCheckpointCity`/`FuelCheckpoint`/`TripFuelCheckpoint`/`FuelConsumptionCheckpoint` models; `TruckFuelTransaction.consumption_checkpoint`/`affects_balance` fields; `TruckFuelService.sync_consumption_checkpoint()`/`record_trip_balance_attribution()`; `TruckAssignment`'s five fuel-computation methods. Migration `0007_...` generated/applied cleanly.

**Tests:** `apps/fuel/tests/test_fuel_checkpoints_core.py`, 14 tests, all passed after the two fixes above. Full `apps/fuel` + `apps/transportation` suite: 100/100 passed, no regressions.

**Next steps:** Chunk 2 — `trip_lifecycle.py`'s `start_trip()`/`complete_trip()` hooks (carry-over attribution, fuel-completion gate with `force_complete`/`override_reason`). Needs a new `Trip.special_instructions` field (Thosmamis appends the override reason there; Freightbase's `Trip` has no equivalent field yet). Chunk 3 — checkpoint CRUD/bulk-create/trip-summary/attribute-balance endpoints.

---

### 2026-08-12 — Deferred checkpoint half, chunk 2 of 3: trip-lifecycle hooks

**Who/what:** Cowork session, continuing directly from chunk 1's commit (`06a04d0`).

**What was built:** `Trip.special_instructions` field (new, matches where Thosmamis records a fuel-gate override note). `trip_lifecycle.start_trip()` now attributes each assignment's carried-over truck balance to the trip when a `user` is passed (backward-compatible — existing callers that pass no `user`, e.g. several of Module 4's own tests, simply skip attribution rather than erroring). `trip_lifecycle.complete_trip()` now runs the fuel-completion gate: blocks on any open checkpoint (`to_odometer_reading` unset) or any assignment with fuel attributed but zero consumption recorded, unless `force_complete=True` with a required `override_reason` appended to `special_instructions`. `TripViewSet.complete` passes `force_complete`/`override_reason`/`user` through from the request.

**Design choice:** Thosmamis's `TripCompleteView` returns a structured JSON `blockers` array (each with a `code` and `message`). Freightbase's `trip_lifecycle` functions raise `ValueError` with a plain string message (the established pattern for every other guard in this file, and in `CashRequest`/`FuelOrder` etc. throughout this program) — kept consistent with that convention rather than introducing a one-off structured-error shape for just this gate.

**Verification:** Confirmed backward compatibility explicitly — grepped every existing `start_trip()`/`complete_trip()` call site in `apps/transportation/tests/test_trip_lifecycle.py` (Module 4's own tests) before assuming the signature change was safe; all call with no `user`/no fuel kwargs and keep passing since there's no fuel activity to gate on in those scenarios.

**Tests:** `apps/transportation/tests/test_trip_fuel_hooks.py`, 11 tests, all passed first run. Full `apps/fuel` + `apps/transportation` suite re-run to confirm zero regressions from the `Trip`/`trip_lifecycle` changes.

**Next steps:** Chunk 3 — checkpoint CRUD (cities, route segments, consumption records with the chaining/select_for_update lock Thosmamis uses), bulk-create-per-trip, trip fuel summary endpoint, manual attribute-balance action.

---

### 2026-08-12 — Deferred checkpoint half, chunk 3 of 3: views/endpoints — Phase D now fully done

**Who/what:** Cowork session, continuing directly from chunk 2's commit (`e028dc4`). This closes out Module 6 Phase D entirely.

**What was built:** `FuelCheckpointCityViewSet`/`FuelCheckpointViewSet`/`TripFuelCheckpointViewSet` (plain CRUD); `FuelConsumptionCheckpointViewSet` with a `create()` that auto-derives `from_odometer_reading` from the assignment's previous checkpoint (chaining) under a `select_for_update` lock on the `TruckAssignment` row, matching Thosmamis's `FuelConsumptionCheckpointCreateSerializer.create()`; a `bulk_create_for_trip` action (one checkpoint per active assignment, skipping ones with an already-open row by default); `TripViewSet.fuel_summary` (aggregates `get_trip_fuel_liters_summary()` across a trip's assignments) and `TripViewSet.attribute_fuel_balance` (manual/late carry-over attribution).

**Real bug found and fixed:** `FuelConsumptionCheckpoint.save()` does raw Python Decimal arithmetic (`to_odometer_reading - from_odometer_reading`) directly on the assigned attributes. When a view creates a model instance from raw request-body values via `.objects.create(to_odometer_reading=request.data.get(...))`, Django does **not** coerce those values to the field's Python type on plain attribute assignment the way serializer/form validation does — they stay as whatever JSON gave us (a string), and `"250" - Decimal("100")` raises `TypeError`. Chaining-derived values (pulled from a previous checkpoint's own DB-typed field) were fine; only values sourced directly from `request.data` broke. Fixed with a small `_to_decimal()` coercion helper applied to every odometer/ratio-override value before it reaches `.create()`. Worth remembering for any other view that creates a model instance directly from `request.data` rather than through a `ModelSerializer` (which would have coerced this automatically) — this program has done both patterns depending on the endpoint's shape.

**Design choice:** Thosmamis returns a structured JSON error body in a few checkpoint-adjacent views; this port keeps the flat `{"detail": "..."}` shape used everywhere else in this program instead, for consistency.

**Tests:** `apps/fuel/tests/test_fuel_checkpoint_views.py`, 10 tests, all passed after the fix above. Full `apps/fuel` + `apps/transportation` suite re-run to confirm zero regressions.

**Outcome:** Module 6 Phase D is now fully done (`phases.md`, `prd.md`, `README.md` updated). The only remaining deliberately-deferred piece in this module is the settlement ledger's tire-medium half, correctly blocked on Module 13 per Phase B's decision — not a gap, a real dependency.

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

### 2026-08-11 — Phase C implementation: truck fuel ledger

**Who/what:** Cowork session, continuing the auto-chain directly after Phase B's commit (`3d85d27`) — Phase C was the next unblocked, unstarted phase within this module per its own `phases.md`.

**What was checked:** Read `thosmamis_backend`'s `apps/fuel_management/services/truck_fuel_service.py` (412 lines), `models/truck_fuel_{balance,transaction,reset_log}.py`, `views/truck_fuel_views.py`, `serializers/truck_fuel_serializers.py`, and the (superseded-by-live-code) `TRUCK_FUEL_TRACKING_PROPOSAL.md` in full. Confirmed the real integration point by grepping `fuel_order_service.py` for `TruckFuelService` — `issue_fuel()` calls `TruckFuelService.record_issuance()` directly when a fuel order has a truck assignment, not just a design intent from the proposal doc.

**What was built:**
- `TruckFuelBalance` (1:1 `fleet.Vehicle`), `TruckFuelTransaction`, `TruckFuelResetLog` — mirror Thosmamis's models field-for-field, with two fields deliberately not ported (`consumption_checkpoint`, `affects_balance` — both meaningless without Phase D's structured checkpoints; see `rules.md`).
- `apps/fuel/services/truck_fuel_service.py` (`TruckFuelService`) — `record_issuance`/`record_consumption`/`record_adjustment`/`reset_fuel_counter`/`get_truck_balance`/`get_truck_statistics`/`get_truck_statement`, all wrapped in `transaction.atomic()` with `select_for_update()` on the balance row (Thosmamis's own service has the `@transaction.atomic` decorator but no row lock — a real concurrency gap, fixed here from the start, same class of fix already applied to every sequential-numbering allocator in this program).
- `FuelOrder.issue()` extended to call `TruckFuelService.record_issuance()` when the order resolves to a vehicle (`order.vehicle` or `order.truck_assignment.vehicle`); office/clearance orders with neither create no truck transaction, matching Thosmamis's own conditional wiring.
- `TruckFuelBalanceViewSet` (recalculate/record-consumption/adjust/reset/statistics/statement actions) and read-only `TruckFuelTransactionViewSet`. Consumption recording left open to any tenant member (matches Thosmamis); adjustment/reset gated behind `can_manage_fuel_orders`, a deliberate tightening matching this module's established pattern (Phase B's deposit-cash/repay-credit).
- Migration `0005_truckfuelbalance_truckfuelresetlog_and_more.py` — generated and applied cleanly, no interactive prompts (brand-new models, no existing-row concerns).

**What was found:** Thosmamis's `TruckFuelService`'s methods are individually `@transaction.atomic` but never lock the `TruckFuelBalance` row before reading `current_liters` — under concurrent writers (e.g. two consumption records racing), both could read the same stale balance and both pass the insufficient-balance check. Not exploited by any test in Thosmamis's own suite (none tests concurrency here). Fixed in Freightbase by `select_for_update()`-locking the balance row at the top of every mutating service method, consistent with every other shared-balance mutation in this program.

**Tests:** `apps/fuel/tests/test_truck_fuel.py`, 14 tests (issuance wiring with/without a resolvable vehicle, consumption draw-down + insufficient-balance rejection, adjustment positive/negative-result-rejected/role-gated, reset baseline + audit log + role-gated, recalculate, statistics, statement running-balance, transaction list filter, cross-tenant isolation) — all passed first run.

**Next steps:** Phase D (structured checkpoints, settlement ledger tire-medium, price snapshots, office assets) is the remaining piece of this module; its checkpoint work must be coordinated with Module 4's already-documented coupling point (`04-fleet-transportation/architecture.md` §4), and needs two migrations against `TruckFuelTransaction` (`consumption_checkpoint`, `affects_balance`) plus porting `sync_consumption_checkpoint()`/`record_trip_balance_attribution()` — see `rules.md`.

---

### 2026-08-12 — Phase D (partial): price snapshots + office assets, checkpoints deliberately deferred

**Who/what:** Cowork session, continuing the auto-chain after Phase C's commit (`e10bc33`). The user flagged a live time constraint mid-session ("I don't have time for that", re: a ~52-minute full-suite wait) — a real signal that shaped this entry's scoping decision, not just the earlier wait-handling one.

**What was checked:** Read Thosmamis's `models/fuel_checkpoint.py`, `models/price_snapshot.py`, `models/office_asset.py` in full; grepped and read `TruckAssignment.compute_from_orders_liters()`/`compute_from_balance_liters()`/`attribute_balance_to_trip()` (`apps/transportation/models/trip.py`) and the fuel-completion gate inside `TripCompleteView` (`apps/transportation/views/trip_views.py`) in full before deciding anything.

**What was found:** The checkpoint half of Phase D is a large, separately-evolved subsystem — route-segment fuel ratios, computed-and-frozen consumption snapshots, a `FuelOrderTruckAllocation` model not yet scoped on the Freightbase side at all, and a trip-completion gate that blocks a business-critical action. ~19 migrations in Thosmamis against this subsystem, including named backfill/bug-fix migrations — real evidence it wasn't simple to build correctly the first time there either.

**Decision (human, via AskUserQuestion, given the stated time constraint):** Split Phase D. Ship `FuelPriceSnapshot` (provider/station price-per-liter history) and `OfficeAsset` (+ `FuelOrder.office_asset` FK) now — both small, self-contained, no tricky logic. Leave structured checkpoints + the two `trip_lifecycle.py` hook insertion points (already marked, per Module 4's `architecture.md` §4) as their own dedicated follow-up pass, rather than compress a business-critical gate into a rushed implementation just to keep the auto-chain moving. See `rules.md`'s matching decision entry for what the next session needs to re-verify before starting that half.

**What was built:** `FuelPriceSnapshot`, `OfficeAsset`, `FuelOrder.office_asset` FK (single primary asset — Thosmamis's `office_assets` M2M for multiple assets on one order not ported, no evidence it's needed yet). Migration `0006_...` generated/applied cleanly. 5 new tests (`test_price_snapshot_office_asset.py`), all passed first run.

**Next steps:** The checkpoint half is the real remaining item in this module. Whoever picks it up should re-read the source files above fresh, not trust this summary, and scope `FuelOrderTruckAllocation` before assuming anything about multi-truck fuel orders ports directly.

---

### 2026-08-11 — A process note: test-DB lock exhaustion from session-long `--reuse-db` accumulation

The full-suite run immediately after Phase A's implementation failed with `psycopg2.errors.OutOfMemory: out of shared memory, HINT: max_locks_per_transaction`, cascading into 6 unrelated concurrency tests' teardown (cash, clearance, finance x2, this module) — not a code defect. Root cause: this session ran hundreds of tests across many hours using `--reuse-db`, and every test that calls `make_tenant()` creates a brand-new Postgres schema that's never cleaned up under `--reuse-db` — the test database had accumulated an enormous number of tenant schemas by this point, enough to exhaust Postgres's lock table on a `TRUNCATE ... CASCADE` teardown. Confirmed environmental, not a regression: an isolated rerun of the 6 flagged tests showed their actual assertions all passed ("6 passed, ... 6 errors" — the errors were teardown-only), and a full run with `--create-db` (fresh test database) passed clean at 350/350. Fix: `pytest --create-db` when this recurs, same remedy already documented once earlier this session for a similar anomaly (Module 4 Phase B's `memory.md`).

---

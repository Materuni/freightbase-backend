# Module 7: Bond — Memory Log

---

### 2026-08-12 — Scaffold + re-verification: found a real gap Thosmamis itself never finished

**Who/what:** Cowork session, continuing the master build order directly after Module 6's completion. Scaffolded from the flat file (`docs/gap-closure/modules/07-bond.md`, left in place) into this six-file structure.

**What was checked:** Confirmed `git log` shows no changes to `apps/bond` (Freightbase) since the flat file was last written — no drift to correct. Read every Thosmamis bond model file in full (`account.py`, `base.py`, `chassis.py`, `config.py`, `exbond.py`, `extension.py`, `inbond.py`, `invoice.py`), `services/invoices.py` in full, `views/inbond_views.py` in full (665 lines — the largest single view file read this session), `admin.py`, `urls.py`, `tasks.py`.

**What was found:**
- The flat file's gap list held up exactly — Freightbase's `apps/bond` really is the strongest-parity module in this program at the model/view level, and the billing gap (no `BondInvoice`/`BondPaymentHistory`) is exactly as described.
- **A real, load-bearing finding not in the flat file:** Thosmamis's own `BondPaymentHistory` model has no API create path at all. `urls.py` registers exactly one router (`InBondDetailsViewSet`); `get_permissions()` references action names (`add_payment`, `bulk_set_payment_status`, `replace_invoices`, `recalculate_cycle_balances`) that grepping the entire app confirms are never defined as methods anywhere — vestigial permission code for actions planned but never built. Payments can only be entered via Django admin in the reference implementation. Confirmed this is a genuine incomplete feature, not a considered design choice, by checking there's no signal/save()-override/service method anywhere that reads `BondPaymentHistory` to recompute `BondInvoice.payment_status` either — the whole payment side of billing is inert in Thosmamis today.
- `ChassisUnit.cleared` (Thosmamis: `ChassisNumber.cleared`) means "assigned to an ex-bond," not "payment settled" — a workflow-status field distinct from billing, set by `create-exbond`. Initially assumed it might be payment-related; confirmed otherwise by reading `create_exbond`'s actual field-setting code (`ch.cleared = True` happens there, unconditional on payment).
- `FuelOrderTruckAllocation`-style dead-reference pattern recurs: `get_permissions()` listing actions that don't exist is the same class of "referenced but never built" gap as this session has now found twice (Module 6's checkpoint system had a similar surface-vs-actual-implementation mismatch, though for a different reason there).

**Decision:** Build a real, working `BondInvoiceViewSet.add_payment` action in Phase A rather than porting Thosmamis's inert model-only version — matches this program's established practice of closing genuine reference-implementation gaps (Module 3's real fix, Module 6's `order_status='rejected'` fix) rather than reproducing them. See `rules.md`'s matching decision entry.

**Scope:** Split into three phases mirroring the flat file's own priority ordering: Phase A (financial layer, P0 — in progress), Phase B (workflow completions, P1), Phase C (automation/dashboards, P2, `generate-letter` sub-item blocked on Module 9).

**Next steps:** Implement Phase A's models/service/views/tests, matching the discipline already established for every other module this session.

---

### 2026-08-12 — Phase A implementation: bond financial layer

**Who/what:** Cowork session, continuing directly from the scaffold pass.

**What was built:** `InBondFile.agency_fee`, `ChassisUnit.cleared` fields; `BondInvoice` (concurrency-safe `invoice_number`, unique-active-cycle constraint) and `BondPaymentHistory` (M2M to `ChassisUnit`) models; `BondInvoiceService` (`current_cycle()`/`get_due_state()`/`generate_due_cycle_invoice()`/`generate_due_for_all_bonds()`) ported byte-for-byte from Thosmamis's date math; `BondInvoice.record_payment()` — a real, working payment-application method closing the gap documented in `rules.md`; `generate-due-invoice` action on `InBondFileViewSet`; read-only `BondInvoiceViewSet` + `add-payment` action. Migration `0003_...` generated/applied cleanly (new fields/models only, no existing-row concerns).

**A real bug found in my own first test draft, not in the ported code:** hand-traced `current_cycle()`'s clamping algorithm to write a "clamps short months" test, and my first expected values were wrong — I'd assumed the original anchor day (31) would be preserved through the roll-back-a-month step, but the algorithm re-clamps against *whichever month it's currently deriving a date in* at each step, not the original anchor's month. So an anchor of Jan 31, viewed in February (28 days), first clamps to Feb 28, and *then* rolling back a month reclamps that 28 against January's day count too — landing on Jan 28, not Jan 31. Caught this by tracing the algorithm by hand before trusting my own test, not by running it and adjusting until green.

**A second test bug, also mine:** `test_generate_due_cycle_invoice_idempotent_for_same_cycle`'s second call used a `today` that (correctly, per the cycle math) fell into the *next* billing cycle rather than the same one — so the test's own premise was wrong, not the idempotency guard. Fixed by picking a second date within the same cycle window.

**Tests:** `apps/bond/tests/test_bond_invoice.py`, 20 tests, all passed after the two fixes above (both test-authoring bugs, not implementation bugs). Concurrency test for `record_payment()` confirms two threads racing to each pay 70 against a 100 invoice: exactly one succeeds, the other gets a clean overpayment rejection, final total is 70 — not a race-condition double-spend or a silent overpay.

**Next steps:** Phase B (workflow completions — `close`/`create-exbond`/`remove-chassis`/bulk chassis-status actions) is the next unblocked phase in this module.

---

### 2026-08-12 — Phase B implementation: workflow completions

**Who/what:** Cowork session, continuing directly from Phase A's commit (`312eec8`).

**What was checked:** Confirmed Freightbase's `ChassisUnit` had no FK to `ExBondFile` at all before this pass — Thosmamis's `ChassisNumber.exbond` FK is load-bearing for `create-exbond`/bulk chassis-status, so this had to be added first (`ChassisUnit.exbond`, nullable, `SET_NULL`) before anything else in this phase could work.

**What was built:** `close`/`create-exbond`/`remove-chassis` actions on `InBondFileViewSet`; `update_chassis_status` (bulk release/exit) on `ExBondFileViewSet`. Guard sets match Thosmamis's `close_bond`/`create_exbond`/`remove_chassis`/`update_exbond_chassis_status` exactly, re-read directly rather than assumed from the flat file's summary.

**Two deliberate structural adaptations, both documented in `rules.md` so neither reads as a shortcut:**
1. `remove-chassis` soft-deletes the `ChassisUnit` row instead of unlinking an M2M relation — Freightbase's chassis-to-bond relationship is a required direct FK, not Thosmamis's M2M, so there's no "unlink, leave the chassis record intact" option available. Same guards, same user-facing effect, different mechanism forced by a real, already-existing shape difference (not something chosen in this pass).
2. Bulk chassis release/exit was placed on `ExBondFileViewSet` as a detail action rather than reproducing Thosmamis's nested `files/{bond}/exbonds/{exbond}/update-chassis-status` URL — Freightbase already has `ExBondFileViewSet` as its own top-level resource, and nesting a nonstandard nested-with-two-PKs URL pattern would be the first of its kind in this program.

**Verification:** Both structural choices were confirmed as *routing/mechanism* adaptations, not *guard-logic* changes, by comparing the actual eligibility filters (`status='active'`, `cleared`/`released`/`exited` combinations) line-by-line against Thosmamis's — every guard ported exactly, only the surrounding plumbing differs.

**Tests:** `apps/bond/tests/test_bond_workflow.py`, 15 tests, all passed first run — no test-authoring bugs this time (unlike Phase A's cycle-math test, this phase's logic was more straightforward state-transition guards, easier to reason about correctly on the first pass).

**Next steps:** Phase C (automation config, due-extensions/due-invoices dashboards, extension→letter generation deferred until Module 9 exists) is the last piece of this module.

---

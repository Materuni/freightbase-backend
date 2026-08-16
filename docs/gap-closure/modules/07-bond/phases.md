# Module 7: Bond — Phases

> Authoritative implementation tracker. See `../../RULES.md` §3 for the phase-completion gate.

## Phase A — Bond financial layer (invoicing + payment)
**Status:** ✅ Done (2026-08-12)
**Depends on:** nothing new — `InBondFile`/`ChassisUnit` already exist and work at the workflow level (confirmed 🟢 near-complete before this pass)

- [x] `InBondFile.agency_fee` field
- [x] `ChassisUnit.cleared` field (written by Phase B's `create-exbond`, read by this phase's due-state calculation)
- [x] `BondInvoice` model — cycle-based, concurrency-safe `invoice_number`, unique-active-cycle constraint
- [x] `BondPaymentHistory` model — M2M to `ChassisUnit`
- [x] `BondInvoiceService` — `current_cycle()`/`get_due_state()`/`generate_due_cycle_invoice()`/`generate_due_for_all_bonds()`, ported byte-for-byte from Thosmamis's date math
- [x] `BondInvoice.record_payment()` — a real, working payment-application method (see `rules.md`'s decision — Thosmamis's own API has no equivalent to port, this closes a genuine gap)
- [x] `generate-due-invoice` action on `InBondFileViewSet`; `BondInvoiceViewSet` (read-only) + `add-payment` action
- [x] Tests: cycle-math correctness (including a real day-of-month clamping subtlety re-derived by hand, not assumed — see `memory.md`), due-state detection, idempotent generation (no duplicate for the same cycle), payment application updating payment_status correctly (not_paid → partially_paid → paid), overpayment rejection, chassis linkage, concurrency test for both invoice numbering and payment recording (two concurrent payments racing to overpay — exactly one succeeds), cross-tenant isolation — `apps/bond/tests/test_bond_invoice.py`, 20 tests

## Phase B — Workflow completions
**Status:** ✅ Done (2026-08-12)
**Depends on:** Phase A (`ChassisUnit.cleared` field must exist before `create-exbond` can set it) — met

- [x] `ChassisUnit.exbond` FK (new — needed for `create-exbond`/bulk chassis-status; Thosmamis's `ChassisNumber.exbond` has a direct equivalent here)
- [x] `close` action on `InBondFileViewSet` — blocks unless every chassis has exited
- [x] `create-exbond` action — assigns chassis to an ex-bond, sets `cleared=True`
- [x] `remove-chassis` action — soft-deletes chassis not yet cleared/released/exited (adapted for Freightbase's FK-based, not M2M, chassis relationship — see `rules.md`)
- [x] Bulk chassis release/exit scoped to one ex-bond — placed as `ExBondFileViewSet.update_chassis_status` rather than nested under `InBondFileViewSet`'s URL (routing adaptation, not a behavior change — see `rules.md`)
- [x] Tests: `apps/bond/tests/test_bond_workflow.py`, 15 tests — close (empty/exited/open-chassis/already-closed), create-exbond (success/closed-bond/already-cleared/wrong-bond), remove-chassis (success/rejects-cleared), bulk release-then-exit across two requests, release-and-exit-same-request, exit-without-release rejected, closed-bond rejection, cross-tenant isolation

## Phase C — Automation & dashboards
**Status:** Not started
**Depends on:** Phase A (`BondInvoiceService.get_due_state()` reused by `due-invoices`); Module 9 (Letters) for the `generate-letter` sub-item only — everything else in this phase is unblocked without it

- [ ] `BondAutomationConfig` — tenant-scoped singleton (extension reminder lead days, forced-autocreate policy)
- [ ] `automation-config` GET/PATCH action
- [ ] `due-extensions`/`due-invoices` dashboard endpoints
- [ ] `BondExtensionService.get_due_state()` (extension due/overdue detection, needed by `due-extensions`) — not yet ported, needs its own re-verification pass against Thosmamis's `services/extensions.py` when this phase starts
- [ ] `generate-letter` action on extensions — sequence after Module 9 has depth, not before
- [ ] Tests: automation config CRUD, due-dashboard correctness

---

## Verification checklist (this pass, 2026-08-12)

- [x] Re-checked `git log` for `apps/bond` (Freightbase) and `apps/bond` (Thosmamis) since the flat file's last edit — confirmed no drift on the Freightbase side
- [x] Read every Thosmamis bond model file (`account.py`, `base.py`, `chassis.py`, `config.py`, `exbond.py`, `extension.py`, `inbond.py`, `invoice.py`) in full, not skimmed
- [x] Read `services/invoices.py` in full for the exact cycle-math and generation logic before reimplementing
- [x] Read `views/inbond_views.py` in full (665 lines) — found the real payment-API gap by grepping for action methods referenced in `get_permissions()` but never defined
- [x] Spot-checked Freightbase's existing `apps/bond` state directly (all model/view/serializer files) before writing any "current state" claim
- [x] Found and documented a real gap in Thosmamis's own code (no working payment-creation API) rather than porting it silently or guessing at what "should" exist
- [x] Logged this verification pass in `memory.md`

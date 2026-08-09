# Module 8: Cash Management — Memory Log

> Dated, append-only running log. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### 2026-08-09 — Initial deep audit + centrality finding + 6-file kit built

**Who/what:** agent deep-audit pass (models + views + the actual payment code path, prompted specifically by the user asking "have you realized cash request management controls office/file/trip expenses?"), followed by conversion into the 6-file structure.

**What was checked:**
- Thosmamis: `apps/cash_management/models/cash_request.py` (FKs to trip, clearance_file, vehicle, service_provider, branch; classification flags; GenericForeignKey), `apps/cash_management/views/cash_request_views.py` — `CashRequestPaymentView` read in full (lines ~551-665+): branch balance re-validated immediately before processing, debit = payment + transaction_charges, structured `INSUFFICIENT_FUNDS` error with `max_payable_amount`, role-based payment-method rule, `cash_request.process_payment()` call.
- Freightbase: `apps/cash/models/request.py` — `CashRequest.record_payment()` read in full: no branch FK, no balance check, just an amount_paid increment.
- Cross-referenced Module 4's `TransportationExpense` — confirmed it links 1:1 to a CashRequest rather than implementing its own payment.

**What was found:**
- This module was initially treated as a peer of the other 12 modules in the first audit pass. It is not — it's the funding chokepoint essentially every expense in the platform routes through. This was missed in the first pass and only surfaced when the user directly asked the centrality question.
- The gap here isn't "some fields are missing" — the module's actual core function (validating and moving real money) doesn't exist. Everything that does exist (CRUD, single-level approve/reject) is a shell around a payment method that doesn't check whether the money is there.
- This gap is structurally identical to and inseparable from Module 1's missing Branch model — neither module's fund-validation work is meaningful without the other.

**Decisions made:**
- Elevated this module's priority and explicitly re-sequenced the README's phasing to couple this module's Phase 0 with Module 1's Branch phase, rather than treating this as an independent "fast win."
- Structured this module's own phases so Phase 0 (fund validation) is gated on Module 1 Phase B/C actually landing, verified via Module 1's memory.md, not just its tracker cell — this is the concrete mechanism enforcing the coupling rather than just noting it in prose.

**Next steps / open questions:**
- Confirm with the business whether the "MD can only pay bank-preferred requests" rule is a universal policy or Thosmamis-specific before porting verbatim (see `design.md` §3).
- Once Module 1's Branch model lands, re-verify this module's assumptions before starting Phase 0 — per `RULES.md` §1, don't trust this doc blindly if significant time has passed.
- Confirm approval-level configuration's interaction with in-flight requests (snapshot-at-creation decision in `phases.md` Phase A) against actual business expectations before building it.

---

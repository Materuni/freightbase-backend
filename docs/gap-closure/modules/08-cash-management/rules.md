# Module 8: Cash Management — Module-Specific Rules

> Adds to, never weakens, `../../RULES.md`. If anything here appears to conflict with the program-wide rules, the program-wide rules win — fix this file.

## Sequencing rules specific to this module

- **Do not start Phase 0 until Module 1's Phase B (Branch model) and Phase C (BranchTransaction ledger) have actually cleared their exit criteria** — check Module 1's `memory.md` for confirmation, not just its tracker cell, per `RULES.md` §1. Building any part of this module's balance-checking logic against a not-yet-real Branch model produces code that has to be rewritten, not extended, once Branch actually lands.
- **Build this module's Phase 0 together with Module 1's Phase B/C, ideally in the same PR sequence** — see Module 1's `rules.md` for the matching note. The two modules' fund-validation logic is one feature split across two docs for module-tracking clarity, not two independent features.
- Phase A (multi-level approval) can be developed in parallel with Phase 0 by a second developer, since it doesn't touch balances directly — but the payment endpoint (Phase 0) must gate on approval_status being fully cleared, so integrate carefully at the boundary rather than merging both in isolation and discovering the gap at the end.
- Phase C (deposit depth) is fully independent and is good parallel-track work for whichever developer isn't on Phase 0/A.

## Tenant-configuration decisions already made for this module

- **`CashSystemConfiguration` is a genuine tenant-scoped singleton** — approval_levels, approver roles/max-amounts, payment_processor_role, and default_currency all vary per tenant. This is the clearest case in the whole gap-closure program of "port this as configurable, don't hardcode it" — treat it as the reference example for how future tenant-config models should be built.
- **Approval-level roles reference Module 1's role-archetype system**, not a free-text role string — do not implement this module's approver-role field as a plain CharField; FK or reference the archetype enum from Module 1 once it exists.

## Exceptions to the default testing/verification rules

- None. This module handles real money debits — follow `RULES.md` §5 in full, especially the concurrency test requirement. The insufficient-funds rejection path and the branch-row lock are the two things most likely to look correct in a code review and still have a race condition; don't skip the concurrency test even under time pressure.

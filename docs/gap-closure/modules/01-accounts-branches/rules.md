# Module 1: Accounts & Branches — Module-Specific Rules

> Adds to, never weakens, `../../RULES.md`. If anything here appears to conflict with the program-wide rules, the program-wide rules win — fix this file.

## Sequencing rules specific to this module

- **Phase A (role-permission layer) must land before any other module's approval-gated work starts** — Modules 3, 4, 5, 6, and 8 all read the role layer this module builds. Don't let another module's implementation get ahead of this one and improvise its own role check "temporarily" — that becomes tech debt every one of those modules has to unwind later.
- **Build Phase 0 (Branch model) together with Module 8's Phase 0, not independently.** Module 8's fund-validation work needs a real `Branch.balance_<currency>` to check against; building Branch here in isolation without immediately wiring Module 8's debit-on-payment logic to it just recreates the original gap under a different module number. Coordinate the two module's phase trackers so these land in the same PR or immediately sequential PRs.
- Phase D and Phase E are independent of Phase B/C and can be picked up by the second developer in parallel once Phase A is done, if two people are working this module simultaneously.

## Tenant-configuration decisions already made for this module

- **Currency list**: multi-currency balances on `Branch`, resolved via a field map (not free-text currency strings) — confirm the exact currency set with the business before Phase B; Thosmamis's alias handling (e.g., "TZS"/"Tsh") should be replicated if still relevant, dropped if not.
- **Job titles / approval roles**: fixed role archetypes for launch (Owner/Admin/HOD-equivalent/Finance-equivalent/Staff), not fully custom per-tenant roles. This is a deliberate scope cut to ship faster — custom roles are a real future feature, not a rejected idea. Document the archetype-to-permission mapping in `design.md` §4 when Phase A starts.
- **Branch hierarchy depth**: `parent_branch` self-FK supports sub-branches, but the launch scope assumes shallow hierarchy (head office + branches, not deep multi-level trees). If the business needs deeper hierarchy, that's a scope conversation before Phase B, not a silent assumption during it.

## Exceptions to the default testing/verification rules

- None currently. Follow `RULES.md` §5 in full, including the concurrency test requirement for `BranchTransaction` approval — this module is exactly the kind of shared-balance, money-adjacent code that rule was written for.

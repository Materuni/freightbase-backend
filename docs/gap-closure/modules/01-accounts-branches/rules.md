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

## Phase E (2026-08-11): `LeaveRequest` placed in `apps.finance`, not `apps.accounts`

Thosmamis's `LeaveRequest` lives in `apps.accounts` alongside `User`. Freightbase's `apps.accounts` is a `SHARED_APPS` entry (public schema — needed so login/membership resolve before a tenant is known, see `architecture.md`). A `LeaveRequest` is inherently per-tenant (an employee's leave *for this tenant*) and references a tenant-scoped `branches.Branch` for payment — it cannot live in a shared-schema app, for the exact same reason `Branch` itself isn't in `apps.accounts` (see `Branch`'s own model docstring). Placed in `apps.finance` instead, which already holds every other employee-approval-then-branch-payment record (`Salary`, `Loan`, `AdvanceSalaryRequest`) and reuses their exact patterns (`select_for_update`/`BranchTransaction` real debit, `IsOwnerOrHOD`/`IsFinance` reuse, `apps.finance.permissions`'s `is_hod`/`is_management` role helpers for queryset scoping).

**A real bug found and fixed, not ported:** Thosmamis's `LeaveRequest.mark_as_paid()` hardcodes `currency = 'TZS'` (`leave_request.py:197`, with its own comment "Default currency, can be made dynamic") when debiting the branch, regardless of what currency the leave amount or the paying branch actually uses. `LeaveRequest` has no `currency` field there at all. Freightbase's version adds a real `currency` field (matching every other money-carrying model in this program) and debits that specific currency — confirmed by a test that pays a USD-denominated leave request against a branch with both TZS and USD balances, asserting only the USD balance moves.

**Client 360 ownership, resolved:** Module 2 owns it — built in Module 2's own Phase B (2026-08-11) once Modules 3/4/5 reached sufficient aggregation depth. This module's Phase E needed no client-overview work of its own beyond recording this resolution.

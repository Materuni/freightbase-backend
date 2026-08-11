# Module 1: Accounts & Branches — PRD

**Status:** 🟢 Feature-complete for documented scope — Phases A–E all done.
**Last verified against live code:** 2026-08-09 (Phases A–D, deep audit pass) / 2026-08-11 (Phase E, once Module 2's Client 360 ownership question resolved).

## 1. Why this module matters

This is the foundation module — almost nothing else in the platform works correctly without it. Two things make it foundational rather than "one of thirteen peers":

First, **the role-permission layer.** Nearly every approval/authorization check in Thosmamis (who can approve a loan, who can process a payment, who can advance a clearance file) depends on role-driven permission classes built on top of job titles defined here. Freightbase currently only has tenant-level membership roles (owner/admin/staff/viewer) — there's no equivalent of "this user is a Head of Department" or "this user is in Finance" for other modules' approval logic to check against. Modules 3, 4, 5, 6, and 8 all have work blocked on this existing.

Second, **the Branch model and its transaction ledger.** Branches hold the actual money the business operates with — multi-currency balances that get debited when a cash request is paid, a bond invoice is settled, a salary is disbursed. Module 8 (Cash Management) cannot perform its core function — validating and debiting real money — until Branch exists here. This isn't a nice-to-have data model; it's the thing that makes "approve this expense" mean something real instead of just changing a status field.

## 2. Scope

**In scope for this round of work:**
- Role-permission layer: role archetypes + reusable DRF permission classes
- Branch model, multi-currency balances, hierarchy, access control
- Branch transaction ledger: deposits, transfers, Finance-HOD approval workflow, balance snapshotting
- Department/JobCategory org structure
- Auth surface completion (logout, password reset, token verify)
- User management views (deactivate/reactivate, bulk update, change password, list-by-department, role options — no driver creation, see `phases.md` Phase D)

**Explicitly out of scope for this round (tracked, not forgotten):**
**Phase E (done, 2026-08-11):**
- Leave requests full workflow — two-step approve→pay, built in `apps.finance` (not `apps.accounts` — see `rules.md`)
- Client 360 / overview endpoint — ownership resolved to Module 2; built there in its own Phase B

**Still out of scope:**
- Custom per-tenant approval roles beyond the fixed archetype set — see `rules.md` for the decision and why this is deferred, not abandoned

## 3. User stories

- As a Finance HOD, I need to approve or reject a branch deposit/transfer with the balance change auditable before/after, so that branch cash movements are controlled and traceable.
- As an MD/HOD, I need role-based permission checks to gate approvals across cash, finance, and fuel requests, so that the right person — and only the right person — can authorize spend.
- As a tenant admin, I need to create branches and assign staff to them with multi-currency balances, so that a company with multiple offices can track money per location the way it actually operates.
- As any authenticated user, I need to reset my password and log out properly (token invalidated), so that account security isn't weaker than a baseline SaaS product.

## 4. Acceptance criteria

- [x] A tenant can create branches, assign users to them, and see per-branch multi-currency balances. (Phase B)
- [x] A branch deposit or transfer requires Finance-HOD approval, correctly updates balances with an auditable before/after trail, and can't be pushed negative even under concurrent requests. (Phase C)
- [x] Approval-eligibility checks (HOD/Finance/MD-equivalent) work, are covered by tests, and are reusable by other modules' approval views (Cash, Finance, Fuel) — not reimplemented ad hoc per module. (Phase A; reused as-is by Module 8's Phases 0/A/B, no ad hoc reimplementation needed)
- [x] Every downstream module doc that currently says "blocked by Module 1" can proceed without further changes here. (Module 8 already fully built on this role layer + Branch/ledger with no changes needed here)
- [x] Password reset, logout (token invalidated, not just discarded client-side), and token-verify all work. (Phase D, 2026-08-09)
- [x] An employee can request leave, have it approved/rejected by an Owner/Admin/HOD, and be paid (real branch debit in the leave's own currency) once approved — with overlap validation preventing two approved leave requests for the same employee on overlapping dates. (Phase E, 2026-08-11)

## 5. Dependencies

| Depends on | Why | Status |
|---|---|---|
| — (this is a Phase 0 foundation module) | — | — |

| Blocks | Why |
|---|---|
| Module 3 (Operations/Clearance) | Status-update authorization (Declaration-HOD / current-holder rule) needs the role layer |
| Module 4 (Fleet/Transportation) | Multiple approval-gated actions need the role layer. (Driver-fields placement resolved 2026-08-09 — `fleet.Driver` already exists independently; nothing to reconcile — see `memory.md`.) |
| Module 5 (Finance/Payroll) | Loan/advance/fine approval chains need the role layer |
| Module 6 (Fuel Management) | Order approval workflow needs the role layer |
| Module 8 (Cash Management) | **Cannot validate or debit real money without Branch existing** — see Module 8's `prd.md` §1 |

## 6. Success metrics

- Zero instances, post-launch, of an approval action being callable by a role that shouldn't have access (verified by the negative-case tests required in `RULES.md` §5, not just manual QA).
- A branch's balance, after any sequence of deposits/transfers/payments, reconciles exactly against its `BranchTransaction` history — no drift.

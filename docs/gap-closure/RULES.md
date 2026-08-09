# Gap-Closure Program — Rules of Engagement

These rules govern how any module in this program gets implemented — by either developer, or by an AI agent working on their behalf. They exist because of a real failure mode we already hit once: Module 8 (Cash Management) was marked "near-complete" after a views/serializers audit that was still wrong about the one thing that mattered most (it had no real fund-validation behind its payment action at all). Documentation goes stale and audits miss things. These rules are the check against that happening again, silently, in a module nobody re-examines before building on top of it.

**This file is the source of truth for process. `README.md` is the source of truth for status. Each module's own `rules.md` may add module-specific exceptions but never weakens what's here.**

---

## 1. Before implementation starts on a module: mandatory re-verification

A module's gap doc (or 6-file kit, see §2) reflects the state of the code **as of the audit that produced it**. Code moves. Do not start writing implementation code against a doc you haven't re-checked.

Before the first line of implementation code for a module (or before resuming after a break of more than a couple of weeks), do all of the following:

1. **Check what changed since the doc was written.** `git log --oneline -- apps/<module>/` in both `thosmamis_backend` and `freightbase-backend` since the doc's last-verified date (see each module's `memory.md` for that date). If either repo moved, re-read the changed files before trusting the doc's gap list.
2. **Spot-check, don't just trust.** Re-read at least 2–3 files in the Freightbase module (a view, a service, a model) that the existing doc characterizes as "confirmed absent" or "confirmed present" — verify the doc's claim against the actual current code, not your memory of the doc. This is exactly the check that would have caught Cash Management's fund-validation gap on the first pass instead of the second.
3. **Re-check cross-module coupling.** Look at every "coordinate with Module X" note in the doc and confirm Module X's current state still matches what this doc assumes. A dependency that was "not started" when this doc was written may have since landed differently than assumed.
4. **Confirm the dependency chain is actually satisfied**, not just checked off. If this module's phases.md says "blocked by Module 1 Phase 0," don't just check that Module 1's tracker cell says done — open Module 1's `memory.md` and confirm its exit criteria (§3) were actually met, tests included.
5. **Record the re-verification.** Add a dated entry to the module's `memory.md`: what you checked, what (if anything) had changed, whether the existing gap list still holds. If it doesn't hold, update `phases.md`/`design.md` before writing code, not after.

This step is not optional and not skippable because "the doc looks recent." Recency doesn't mean correctness — the original Cash Management doc was written in the same session as the code it was describing and was still wrong.

---

## 2. Required files before implementation starts on a module

Every module gets a folder at `modules/<NN>-<slug>/` containing six files before any implementation PR is opened against it. If the module currently exists as a single flat file (most of them do, as of this writing — see `README.md`), the first step of starting work on it is converting it into this structure, carrying forward everything already known and adding what's missing.

| File | Purpose |
|---|---|
| `prd.md` | What "done" means for this module in business terms — scope, user stories, acceptance criteria. Written for someone who will never read the code. |
| `architecture.md` | How this module fits the system: data model, relationships, **data flow maps** (see §4), integration points, multi-tenancy considerations. |
| `design.md` | How it's actually built: API surface, state machines, business rules, permission matrix, edge cases. Written for the developer about to write the code. |
| `phases.md` | The authoritative, checkbox-driven implementation plan. This is what gets checked off, phase by phase — not a copy, **the** copy. |
| `rules.md` | Module-specific process exceptions or emphases on top of this file. Most modules will just say "no exceptions, follow RULES.md." |
| `memory.md` | Dated running log: verification passes, decisions made, deviations, discoveries, blockers and how they were resolved. This is what makes re-verification (§1) fast instead of a full re-audit every time. |

Templates for all six live in `_templates/`. Two modules (`01-accounts-branches/`, `08-cash-management/`) are fully instantiated already as worked examples — read those before generating a new module's kit so the tone and depth match.

---

## 3. Phase completion gate

A phase in `phases.md` is not done until **all** of the following are true — not most, not "basically":

- [ ] Every task checkbox for the phase is checked in `phases.md`.
- [ ] Every new piece of business logic has a test, and **the full existing test suite still passes** — a phase that breaks something outside its own scope is not complete, it's a regression waiting to be found later by someone else.
- [ ] Every new or changed data path introduced by the phase is documented in `architecture.md`'s data flow section, per the template in §4. If a phase touches money, tenant isolation, or an approval/authorization check, this is not optional.
- [ ] The module's own status line (top of `prd.md` or the folder's summary) is updated to reflect the new state.
- [ ] `README.md`'s master tracker row for this module is updated in the same PR — status emoji, and a short note if the status is nuanced (see how Module 8's row already does this: "🟢 CRUD near-complete, 🔴 core fund-validation not started").
- [ ] `memory.md` has a dated entry: what was built, what was decided, what surprised you, what the next person should know before touching this again.

Do not start the next phase until the current one has cleared this gate. If a phase is partially done and you're stopping, say so explicitly in `memory.md` and leave the checkboxes unchecked — a half-checked box is worse than an honest "not done."

---

## 4. Data flow monitoring — required for every phase

For every new or materially changed piece of functionality in a phase, document the data flow in the module's `architecture.md` using this shape:

```
### <Operation name, e.g. "Cash request payment">
- **Source**: where the data/trigger originates (e.g. "POST /api/v1/cash-requests/<id>/record_payment/, called by a cashier from the CashRequest detail screen")
- **Used by / read by**: what reads this data as part of the operation, and why (e.g. "CashRequest.branch (to find the paying branch), CashSystemConfiguration (to check if this amount needs a second approval level)")
- **Altered by / written to**: every write that happens as a consequence, in order (e.g. "1. Branch.balance_<currency> debited by amount+charges via BranchTransaction.  2. CashRequest.amount_paid incremented, payment_status recalculated.  3. NotificationOutbox event queued for the requester.")
- **Final destination**: where this ends up being read again downstream (e.g. "Branch balance feeds Module 12's dashboard KPIs and blocks/allows future payments from the same branch; CashRequest.payment_status feeds Module 3/4's expense-status displays on the linked clearance file/trip.")
- **Tenant isolation check**: one line confirming this operation cannot read or write another tenant's data (cite the queryset/permission that guarantees it).
```

This exists because the most expensive bugs in a multi-tenant financial system are exactly the kind that a code read alone doesn't surface — a write that lands in the wrong place, a read that should have been scoped tighter. Writing the data flow down forces the question "where does this number come from and where does it go" to be answered explicitly instead of assumed.

---

## 5. Testing requirements (see also `cross-cutting/01-testing-quality.md`)

- Every new model with business logic (methods, state transitions, computed fields) gets unit tests for that logic, including the failure/rejection paths, not just the happy path.
- Every new permission/authorization check gets a test proving the negative case (the wrong role/tenant/ownership is rejected), not just that the right one is accepted.
- Every operation touching money or a shared balance (Branch, Subscription, any ledger) gets a concurrency test where it's plausible two requests could race (see Module 1/8's insufficient-balance-under-concurrent-payment case as the template).
- Every new tenant-scoped model gets a cross-tenant isolation test: create it in tenant A, confirm tenant B's queryset never returns it.
- Run the **full** test suite before opening a PR, not just the new tests. `pytest` at the repo root, not a scoped path.

---

## 6. Master status update protocol

`README.md`'s master tracker table is the single place anyone (including a new developer or an agent picking up the project cold) should be able to look to understand overall progress. Keep it honest:

- Update the module's tracker row in the same PR that changes its state — never as a separate "update docs" commit days later.
- Use a compound status note when a module is unevenly done (see Module 8's row) rather than rounding up to the nearest clean status. "Near-complete" should mean near-complete at the thing that matters, not just at CRUD.
- If a re-verification pass (§1) finds the existing status was wrong, correct it immediately and note why in the module's `memory.md` — don't quietly leave a stale status in place because changing it feels like admitting the last audit was incomplete. It happened once already (Module 8) and getting caught early is the entire point of this process.

---

## 7. When in doubt

If a module's doc, another module's doc, and the live code disagree with each other, **the live code wins**, and the docs get corrected as part of whatever PR discovered the disagreement — not filed as a follow-up ticket. Docs describe the code; they don't get to outvote it.

# <Module Name> — Phases

> This is the authoritative, checkbox-driven implementation tracker for this module — not a copy of the plan, **the** plan. See `RULES.md` §3 for what "done" requires for each phase before moving to the next, and `modules/08-cash-management/phases.md` for a worked example.

## Phase 0 — <name, if this module has a blocking prerequisite phase>
**Status:** <not started / in progress / blocked on <what> / done>
**Exit criteria (per RULES.md §3):** all checkboxes checked · full test suite passes · data flow documented in `architecture.md` · this file + `prd.md` status line + `README.md` tracker row updated · `memory.md` entry added

- [ ] <task>
- [ ] <task>
- [ ] Tests: <what, specifically>

## Phase A — <name>
**Status:** <...>
**Depends on:** Phase 0 (this module) <and/or other modules — be explicit>

- [ ] <task>

## Phase B — <name>
**Status:** <...>

- [ ] <task>

---

## Verification checklist (fill in once, before Phase 0 starts — see RULES.md §1)

- [ ] Re-checked `git log` for both repos since this doc's `prd.md` "last verified" date
- [ ] Spot-checked at least 2–3 files against the doc's claims, not just trusted them
- [ ] Re-checked every "coordinate with Module X" / "depends on Module X" note against that module's actual current state
- [ ] Confirmed upstream dependencies' exit criteria were actually met (opened their `memory.md`, not just their tracker cell)
- [ ] Logged this verification pass in `memory.md`

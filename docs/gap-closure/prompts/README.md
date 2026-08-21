# Claude Code Prompts — Gap-Closure Implementation

This folder has ready-to-paste prompts for running actual implementation work through **Claude Code** (in a terminal, on a machine with this repo checked out and Docker running) rather than through Cowork. Cowork's sandbox can write files and docs but can't reach this project's PostgreSQL database or GitHub — Claude Code, running locally against your real `docker compose` stack, can run migrations, run the real test suite, and actually fix errors it hits. Use these prompts for that half of the work.

## How to use a prompt

1. Make sure Docker is running and you're in the `freightbase-backend` repo root.
2. Bring up the database and cache: `docker compose up -d db redis`
3. Open a terminal in the repo and start Claude Code: `claude`
4. Copy the full contents of **`01-accounts-branches/phase-A.md`** and paste it as your first message.
5. Let it run. It reads the module's docs, re-verifies them against live code, implements, runs the real test suite, fixes failures, updates the tracking docs, and commits locally — that's the whole point of these prompts, so you don't have to supervise every step.

## This is a full auto-chain — one prompt leads into the next by itself

Every prompt file ends with an instruction to open and start the *next* prompt in the build order as soon as its own phase-completion gate is cleared, in the same Claude Code session. The `gap-closure-module-workflow` skill carries this same order too — saying "continue the gap-closure chain" works exactly the same as pasting the next file below, and is the more reliable trigger since it doesn't depend on remembering which file comes next.

**Progress so far (update this as steps clear):** Steps 1–12 and 14 are done, and step 15 is done too — Module 1 Phases A–D, Module 8 Phases 0/A/B/C, Module 2 Phase A, Module 4 Phases A–D (feature-complete), the `apps.operations` structural split, Module 3 Phases A–D (feature-complete), and Module 5 Phases A–C (feature-complete). All local commits, not pushed; 301/301 full-suite passing as of `559dd8c`. **Note:** Module 3 Phases B–D and Module 4 Phases B–C were each built once against a wrong local Thosmamis checkout (`Backend/thosma-mis`, stale, differently-remoted from the correct `Backend/thosmamis_backend`), caught mid-Phase-C, reset with `git reset --hard` back to the structural-split commit, and redone correctly — see both modules' `memory.md`/`rules.md` for the full account. Step 13 (accounts Phase E) remains deliberately deferred. Next actionable step: step 16, `other-modules/06-fuel-management.md`.

1. `01-accounts-branches/phase-A.md` — role-permission layer, blocks everything else — ✅ done
2. `01-accounts-branches/phase-B.md` — Branch model — ✅ done
3. `01-accounts-branches/phase-C.md` — transaction ledger — ✅ done
4. `08-cash-management/phase-0.md` — fund validation — ✅ done
5. `08-cash-management/phase-A.md` — multi-level approval — ✅ done
6. `08-cash-management/phase-B.md` — payments & bulk operations — ✅ done
7. `08-cash-management/phase-C.md` — deposit depth — ✅ done
8. `01-accounts-branches/phase-D.md` — Department/JobCategory + fuller auth — ✅ done
9. `other-modules/02-directory-clients.md` — Phase A done; Phase B (Client 360) was blocked on Module 5 not existing — **now unblocked**, Module 5 is done, revisit if picking Module 2 back up
10. `other-modules/04-fleet-transportation.md` — Phase A done (trip lifecycle state machine)
11. `structural/split-operations-into-transportation-and-clearance.md` — split `apps.operations` into `apps.transportation` and `apps.clearance`, `apps.fleet` untouched — ✅ done
12. `other-modules/03-operations-clearance.md` — now inside `apps.clearance` — ✅ done, all Phases A–D, feature-complete for documented scope
13. `01-accounts-branches/phase-E.md` — deferred driver/leave/client-overview work (not started, deliberately deferred — skip unless a human decides to pick it up)
14. Module 4 Phases B–D (vehicle compliance, driver depth, trip financials) — now inside `apps.transportation` — ✅ done, all phases A–D, feature-complete for documented scope (Phase D built after Module 5, once its dependency was actually met — order flipped from this list, matches the real dependency)
15. `other-modules/05-finance-payroll.md` — ✅ done, all Phases A–D, feature-complete for documented scope (Phase D: PayrollProfile + projected EOM + PDF + bank TXT, 2026-08-20)
16. `other-modules/06-fuel-management.md` — **next actionable step**
17. `other-modules/07-bond.md`
18. `other-modules/09-letters.md`
19. `other-modules/10-notifications.md`
20. `other-modules/11-documents.md`
21. `other-modules/12-reports-analytics.md`
22. `other-modules/13-inventory.md` — the last one; it ends the chain instead of opening another file

**The chain has one built-in off-ramp: a genuine blocker.** Every prompt is explicit that if it hits a business rule that needs a human call, or discovers a dependency isn't actually met despite what a doc says, it stops right there, writes the situation into that module's `memory.md`, and reports what needs a decision — instead of guessing on real financial logic and continuing anyway. If that happens partway through, read its summary, resolve whatever it flagged, and paste the next prompt in the list above yourself to pick the chain back up.

You don't have to run the whole chain in one sitting — stopping the session after any prompt and resuming later with the next one in the list works exactly the same way, since every prompt starts with its own re-verification pass regardless of whether it was auto-continued into or started fresh.

When the chain stops (either finishing all 20 or hitting a blocker), review the summary and `git diff`/`git log` on whatever branches got created. **Nothing in this folder will ever push or open a PR — that's deliberately left to a human.** Push when you're satisfied.

For the 11 modules that start out in flat-file form, their prompt begins with a scaffolding step (converting the flat file into the full six-file kit) before implementation.

## The rules every prompt enforces

Every prompt in this folder is an instantiation of `../RULES.md` — the pre-implementation re-verification pass, the phase-completion gate (tests + data-flow documentation + status updates), and the testing requirements are the same rules a human developer is expected to follow, just written out explicitly enough for Claude Code to execute unsupervised. If you ever suspect a prompt and `RULES.md` disagree, trust `RULES.md` and fix the prompt.

**No prompt in this folder will ever push to a remote or open a pull request.** That boundary is intentional — this program handles real financial logic (branch balances, cash debits), and a human should look at a diff before it goes anywhere near `main`. If you want to change that later, that's a deliberate policy change to make explicitly, not something to quietly drop from a prompt.

## Files in this folder

- `_template.md` — the reusable prompt for a module already in six-file format (fill in module/phase and go)
- `_template-flat-file.md` — the reusable prompt for a module still in flat-file format (scaffolds first, then implements)
- `01-accounts-branches/` — one prompt per phase (A–E)
- `08-cash-management/` — one prompt per phase (0, A, B, C)
- `other-modules/` — one scaffold-and-implement prompt per remaining module (02, 03, 04, 05, 06, 07, 09, 10, 11, 12, 13)
- `structural/` — one-off, cross-cutting tasks that don't belong to a single module's phase list (e.g. the `apps.operations` split)

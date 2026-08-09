# <Module Name> — Module-Specific Rules

> This file adds to, and never weakens, the program-wide `../../RULES.md`. Most modules will have short files here — that's fine, it means the default process works. Only add a rule here if this module genuinely needs an exception or extra emphasis.

## Sequencing rules specific to this module

<e.g. "Do not start Phase A until Phase 0 is verified complete with passing tests — Phase A builds on a fund-validation mechanism that doesn't exist without it." Copy the pattern from `modules/08-cash-management/rules.md` if this module has a similar hard-blocking internal phase order.>

## Tenant-configuration decisions already made for this module

<Pull forward from the original gap-closure doc's "Tenant-configuration decisions" section. These are decisions, not open questions, by the time this file exists — if something is still genuinely undecided, it belongs in `prd.md` §2 (scope) as a blocker, not here.>

## Exceptions to the default testing/verification rules

<Only fill this in if this module genuinely needs something different from `RULES.md` §5 — e.g. a module with no money/tenant-boundary implications might reasonably skip the concurrency-test requirement. State the exception and why. Default: no exceptions, follow RULES.md.>

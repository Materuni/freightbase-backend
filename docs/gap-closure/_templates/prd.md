# <Module Name> — PRD

> Template. Delete this line and everything in angle brackets once filled in. See `RULES.md` §2 for when this file is required and `modules/08-cash-management/prd.md` for a worked example.

**Status:** <🔴 Not started / 🟡 Partial / 🟢 Near-complete / ✅ Complete>
**Last verified against live code:** <date> by <who/what — e.g. "deep audit pass" or "re-verification per RULES.md §1">

## 1. Why this module matters

<One or two paragraphs, in business terms, not code terms. What does this module let the business do that it can't do without it? Who uses it day to day? If this module is more than "one of thirteen peers" — e.g. it's a hub other modules depend on — say so explicitly here, the way Module 8's PRD does for Cash Management.>

## 2. Scope

**In scope for this round of work:**
- <bullet list>

**Explicitly out of scope (and why):**
- <bullet list — e.g. "Multi-currency FX conversion — Thosmamis doesn't do this either, no need to invent it here">

## 3. User stories

<Write these from the perspective of the actual role that uses the feature — cashier, HOD, MD, driver, client-facing account manager — not "as a developer, I want...". Pull from the gap doc's original findings where they exist.>

- As a <role>, I need to <action>, so that <business outcome>.

## 4. Acceptance criteria

<Copy forward from the original gap-closure doc's "Acceptance criteria" section, refined as needed. These should be testable, specific, and — critically — should test the thing that actually matters, not just that an endpoint returns 200. See Module 8's "cannot be marked paid without a verified, sufficient branch balance" criterion as the standard to match.>

- [ ] <criterion>

## 5. Dependencies

<What must be true/built before this module's implementation can start or complete. Cross-reference other modules' folders directly.>

| Depends on | Why | Status |
|---|---|---|
| <Module N> | <reason> | <status> |

## 6. Success metrics

<How would you know, after shipping, that this actually worked — not just "tests pass" but "a real tenant using this reports X" or "no cross-tenant leak found in Y weeks of production use.">

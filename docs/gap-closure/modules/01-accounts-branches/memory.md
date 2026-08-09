# Module 1: Accounts & Branches — Memory Log

> Dated, append-only running log. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### 2026-08-09 — Initial deep audit + 6-file kit built

**Who/what:** agent deep-audit pass, full views/serializers/models re-pass (not just models), followed by conversion into the `prd.md`/`architecture.md`/`design.md`/`phases.md`/`rules.md`/`memory.md` structure.

**What was checked:**
- Thosmamis: `apps/accounts/models` (User, Membership, Branch, BranchTransaction, Department/JobCategory), `apps/accounts/views/organization_views.py` (`BranchTransactionApprovalView`, lines ~1118-1330 — atomic, `select_for_update`-locked, before/after balance snapshotting, paired `transfer_in` record on transfer approval), role-permission helper methods and DRF permission classes used across other Thosmamis modules.
- Freightbase: `apps/accounts/views/team.py`, `apps/accounts/views/auth.py` — confirmed seat-limit enforcement (`can_add_seat`) and last-owner protection patterns exist and are solid. Confirmed no `Branch`/`BranchTransaction` model exists at all. Confirmed no role-permission layer beyond tenant membership roles (owner/admin/staff/viewer).
- `freightbase/settings/base.py` — confirmed `apps.accounts` is in `SHARED_APPS`.

**What was found:**
- Freightbase's auth/membership foundation (login, seat limits, last-owner protection) is genuinely solid — better in some respects than assumed before this pass.
- The role-permission layer gap is more load-bearing than it first appeared: it isn't just this module's own gap, it's the reason Modules 3/4/5/6/8 all have unauthorized or under-authorized approval actions. Fixing it here removes a whole class of gaps documented in those other modules' docs.
- Branch model is completely absent — not partially built, not stubbed. This is the root cause of Module 8's missing fund-validation (see Module 8's `prd.md` §1 and this doc's cross-reference).
- The shared-app-vs-tenant-app placement question for `Branch` was not previously flagged anywhere — surfaced during this pass, documented in `architecture.md` §1 and §4 as a decision to make explicitly, not accidentally.

**Decisions made:**
- Treat Phase A (role layer) as the true Phase 0 of the entire gap-closure program, not just this module — every other module's phasing assumes it exists.
- Explicitly couple this module's Branch-model phase with Module 8's fund-validation phase in the README's suggested phasing, rather than sequencing them as independent "fast wins."
- Fixed role archetypes (not fully custom per-tenant roles) for launch — scope cut, not a rejected idea; see `rules.md`.

**Next steps / open questions:**
- Confirm currency list and any alias handling requirements with the business before Phase B starts.
- Resolve driver-fields-on-User vs. separate `fleet.Driver` with whoever picks up Module 4 — currently undecided, blocks Phase E only, not Phases A-D.
- Before Phase A actually starts coding, re-run the `RULES.md` §1 re-verification protocol if more than ~2 weeks have passed since 2026-08-09 (git log check, spot-check 2-3 files, don't trust this doc blindly).

---

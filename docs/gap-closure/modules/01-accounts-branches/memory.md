# Module 1: Accounts & Branches — Memory Log

> Dated, append-only running log. Newest entry at the top. Never delete an entry; if something turned out to be wrong, add a new entry correcting it and say so.

---

### 2026-08-19 — Cashier vs Head of Finance split; department on member invite/patch; User Management UI

**Who/what:** agent, implementing User Management Thosmamis-parity (frontend Module 1 Phases D–E) plus the launch-scope simplification that had collapsed cashier and Head of Finance into one `finance` archetype.

**What changed:**
- New Membership archetype `cashier`. Existing `finance` members stay Head of Finance (they already approve). `User.is_finance()` / `IsFinance` now match `finance` **or** `cashier`. `User.is_head_of_finance()` / `IsHeadOfFinance` stay `finance` only. `can_process_payment` accepts either. Last-approver protection still covers only Head of Finance, not cashiers.
- `MemberSerializer` now includes `department_id` / `department_name` / `department_category` / `job_category_id` / `job_category_name` from tenant-schema `DepartmentAssignment`. Invite and `PATCH /auth/team/<id>/` accept `archetype`, `department_id`, `job_category_id`.
- Invite/patch authority aligned with bulk-update: Owner, Admin, **or HOD** (`IsOwnerOrHOD`), matching Thosmamis's MD-or-HOD user-admin gate. Last-owner / last-Head-of-Finance guards unchanged.

**Frontend:** `/team` Users table (tabs, filters, invite/edit modals), `/team/departments` (CRUD + job categories tab), `/team/bulk`. Nav is a User Management dropdown, route-gated with `RequirePermission`.

**Why not Django Groups:** still out of scope — role + archetype remains the one source of truth (`rules.md`). The improvement over Thosmamis is keeping that model while restoring cashier ≠ Head of Finance.

---

### 2026-08-11 — Gap found and fixed during frontend Phase A: self-identity endpoints didn't return `archetype`

**Who/what:** agent, working the frontend gap-closure program's Module 1 Phase A (`freightbase-frontend`), doing this module's mandatory re-verification pass before building against it.

**What was found:** `MeView` (`GET /api/v1/auth/me/`), `LoginSerializer` (`POST /api/v1/auth/login/`), and `HandoffLoginView` (`POST /api/v1/auth/handoff/`) all returned `role` but not `archetype`, even though `archetype` has existed on `Membership` since this module's own Phase A (2026-08-09) and `MemberSerializer` (`GET /api/v1/auth/team/`) already exposes it per-row. Verified live: registered a real demo tenant via `/api/v1/auth/register/` against a locally-running dev server, logged in, curled `/me/` — confirmed no `archetype` key in the response. This is exactly the gap the frontend module's `design.md`/`architecture.md` flagged as "confirm the exact endpoint during Phase A implementation" — the more-direct `/me/` endpoint does exist, but was incomplete for this purpose.

**What was fixed:** added `"archetype": membership.archetype` (or `m.archetype if m else None` for `MeView`) to all three response shapes — `apps/accounts/serializers/auth.py` (`LoginSerializer`), `apps/accounts/views/auth.py` (`HandoffLoginView`, `MeView`). Added `apps/accounts/tests/test_self_identity.py` (4 tests, none of these three views had any test coverage before this): `MeView` with an active membership and with none, `LoginSerializer`, `HandoffLoginView` — all assert `archetype` is present and correct. Re-ran `apps/accounts` + `apps/branches` full suites to confirm no regression.

**Why fixed here rather than filed as a frontend-side workaround:** `RULES.md` §7 — live code wins, and a disagreement discovered while building against it gets corrected in the same pass, not deferred. The alternative (frontend fetches the full `/api/v1/auth/team/` list and self-filters by username) would work but wastes a call and leaks the whole team roster into every session-restore, for a value that belongs on the one-row self-lookup endpoint. Scope stayed minimal: three one-line additions plus tests, not a new phase.

---

### 2026-08-09 — Phase D (Department/JobCategory + fuller auth + user management) implemented — Module 1 essentially complete (Phase E remains, deliberately deferred)

**Who/what:** agent, same session, immediately following the re-verification pass below.

**What was built:**
- `apps/departments/` (new `TENANT_APPS` app): `Department`, `JobCategory`, `DepartmentAssignment` (the `BranchAuthorization`-pattern junction, not a FK on `Membership` — see `architecture.md` §4), full CRUD viewsets.
- `rest_framework_simplejwt.token_blacklist` added to `SHARED_APPS` + migrated. `LogoutView` (blacklists the refresh token; best-effort on an already-invalid token, matching Thosmamis's own reasoning for this specific endpoint — a logout should succeed from the client's perspective either way).
- `PasswordResetRequestView`/`PasswordResetConfirmView` — a **real** implementation (Django's stateless `PasswordResetTokenGenerator`), replacing Thosmamis's complete stub. `VerifyTokenView`.
- `apps/accounts/views/user_management.py`: `ChangePasswordView`, `UserRoleOptionsView`, `UsersByDepartmentView`, `UserBulkUpdateView`.
- `TeamMemberView.patch()` extended with last-Finance-archetype-member protection, alongside the existing last-owner protection.
- `AUTH_PASSWORD_VALIDATORS` (was unset project-wide — see the finding below).
- `apps/departments/tests/test_department.py` (5) + `apps/accounts/tests/test_phase_d.py` (22).

**Decisions made this phase** (beyond the driver-fields resolution and password-reset-is-a-stub finding already recorded below):
- **Delivery for password reset ended up being neither in-app notifications nor the response body — a real design correction made mid-phase.** First attempt used `apps.notifications.notify()`, which failed immediately in testing: `Notification` is tenant-scoped, and this endpoint runs on the public apex before any tenant is selected — there's no single tenant schema to write into, and a multi-tenant user has no one "right" tenant anyway. Second attempt returned the token in the response, which failed a different way: doing that only when the email matched turns the response into an account-enumeration oracle (an attacker can tell registered emails from unregistered ones by whether a token comes back). Settled on: uniform response always, token logged server-side only. Test coverage derives the token independently (same stateless generator, called with the same inputs) rather than trying to exfiltrate it from logging, since test settings globally disable logging (`logging.disable(logging.CRITICAL)` in `freightbase/settings/testing.py`) — real production logs would have it; the test doesn't need to read it back through that particular pipe to prove the confirm endpoint works correctly.
- **Last-approver protection covers Finance archetype only, not HOD.** Module 8's approval flow lets an Owner substitute for any missing approver; Module 1's own `IsHeadOfFinance` doesn't. Protecting HOD the same way would guard against a scenario that can't happen. See `design.md` §8.
- **No separate deactivate/reactivate endpoints** — extended the existing `TeamMemberView.patch()` instead, since "deactivate a user" in a multi-tenant system can only sensibly mean "suspend their membership in this tenant," which that endpoint already does.

**A real, separate infrastructure gap found and fixed in the same pass (RULES.md §7):** `AUTH_PASSWORD_VALIDATORS` was never set anywhere in this project — Django silently defaults it to `[]`, so every `validate_password()` call project-wide (not just this phase's two new ones) has always been a no-op. Added Django's standard four validators. Confirmed no other call site in the codebase depended on the old (non-)behavior before making the change.

**Verification:** Full suite — 123 passed (96 from Module 8's completion + 22 accounts + 5 departments), 0 regressions.

**Next steps:** Module 1 is functionally complete except Phase E, which is deliberately deferred (leave requests need a real business-priority conversation; client-overview ownership needs Module 2 to exist first — Module 2 doesn't yet). Per the program's master build order, Module 2 (Directory/Clients) is next.

---

### 2026-08-09 — Phase D re-verification pass, before any code written

**Who/what:** agent, continuing straight from Module 8's completion into Phase D (the next unstarted phase in the program's master build order).

**Git log check:** No commits touching `apps/accounts` in either repo since the last check.

**Three findings from reading the live code directly, not trusting the docs:**

1. **The driver-fields-on-User-vs-`fleet.Driver` question this doc (and Phase E) flagged as "undecided" is already resolved — in Freightbase's own code, not Thosmamis's.** `apps/fleet/models/driver.py` already has a complete, independent `Driver` model (`full_name`, `license_number`, `phone`, `assigned_vehicle` FK) with no relationship to `accounts.User` at all — a driver isn't a platform login account in Freightbase, just a personnel record Module 4 owns. There was never a competing "driver fields on User" implementation to reconcile against. Phase D's "driver creation" checklist item and Phase E's "resolve... with Module 4" item are both moot — corrected in `phases.md`.
2. **Thosmamis's `UserDeactivateView` has no last-owner/last-approver protection at all** — only "can't deactivate yourself" and "can't deactivate a superuser." This doc's `design.md` §6 already anticipated this gap correctly and explicitly instructed building real protection using Freightbase's own `TeamMemberView.patch()` last-owner pattern, not porting Thosmamis's weaker version — so no correction needed here, just confirmation to follow the doc's existing instruction rather than Thosmamis's actual (weaker) behavior.
3. **Thosmamis's password reset is a complete stub.** `PasswordResetRequestView`/`PasswordResetConfirmView` (`apps/accounts/views/auth_views.py`) are both `# TODO: Implement...` — no token is ever generated, no email is ever sent, and confirm never actually changes the password; both just return a canned success message. This can't be "ported" as done — it was never done in the source system either. Building it for real this phase using Django's stateless `PasswordResetTokenGenerator` (no new model needed) and delivering the token via the existing in-app notification system (`apps.notifications.services.notify`), since **no `EMAIL_BACKEND` is configured anywhere in this project** — that's a separate, genuine infrastructure gap, not something to silently paper over by pretending an email went out. Documented as a deliberate, honest scope boundary, not a hidden stub.

**Recorded before writing code**, per `RULES.md` §1 step 5.

---

### 2026-08-09 — Phase C addendum #2: `reversal` type + `is_reversal`/`reversed_by` (discovered while building Module 8 Phase B)

**Who/what:** agent, continuing straight from Module 8 Phase 0/A/C into Phase B (bulk payment + cancellation), which needs to reverse a debit it already made.

**What was found:** Reading Thosmamis's `BulkPaymentBatch.cancel_bulk_payment()` for Module 8 Phase B (see that module's `memory.md`) showed it relies on `BranchTransaction.is_reversal` and a `reversed_by` self-reference to know what's already been undone — fields this module's `BranchTransaction` didn't have yet, since Phase C only needed the forward (debit) side.

**What was built:** `BranchTransaction.TRANSACTION_TYPES` gained `reversal`; added `is_reversal` (boolean) and `reversed_by` (self `OneToOneField`, `SET_NULL`) — migrations `0004_branchtransaction_is_reversal_and_more` and `0005_branchtransaction_reversed_by`. `reversed_by` is what stops a second cancellation attempt from crediting a branch twice: a reversal query filters on `reversed_by__isnull=True`, so once an original transaction has been reversed once, it's excluded from being reversed again.

**Verification:** `apps/branches` suite still 24/24 after both additions — purely additive.

---

### 2026-08-09 — Phase C addendum: `expense`/`external_payment` + generic source link (discovered while starting Module 8 Phase 0)

**Who/what:** agent, continuing straight into Module 8's Phase 0 re-verification pass, which requires reusing this module's `BranchTransaction`/`Branch.update_balance()` for cash-request payments per Module 8's own `design.md` §6.

**What was found:** Thosmamis's `BranchTransaction` has a generic `content_type`/`object_id` relation I deliberately dropped during Phase C, on the assumption it was only ever used for the Branch-to-Branch self-reference (which I replaced with an explicit `destination_branch` FK — that call still stands, it's a real simplification for that specific case). Reading Module 8's actual payment code revealed the *real* reason Thosmamis keeps a generic relation on this model: `expense`/`external_payment` transactions need to link back to whatever non-Module-1 record initiated them (a `CashRequest` today; Module 8's own `design.md` §6 already flags Module 5's payroll/loan disbursements as a near-future second consumer of the identical shape). A direct FK from `BranchTransaction` to `CashRequest` would point this foundation module's model at a later module's model — backwards. A generic relation is the correct tool here, not the mistake I took it for during Phase C.

**What was built:** `BranchTransaction.TRANSACTION_TYPES` gained `expense`/`external_payment` (created directly `Active`/`Approved` — unlike deposit/transfer, there's no second Pending-approval state to model, since the initiating module's own approval chain already gated the action before payment was attempted). Added `source_content_type`/`source_object_id`/`source` (generic FK) — migration `0003_branchtransaction_source_content_type_and_more`. `object_id` is a `CharField`, not `PositiveIntegerField`, since consumer models (e.g. `CashRequest`) use UUID primary keys.

**Verification:** `apps/branches` suite still 24/24 after the change — purely additive, nothing existing depended on the absence of these fields.

---

### 2026-08-09 — Phase C (BranchTransaction ledger) implemented

**Who/what:** agent, same continuous session as Phases A and B.

**Decisions made this phase:**
- **`destination_branch` FK added to `BranchTransaction`**, not in the literal field list `phases.md` gave, but required by the state machine `design.md` already documented ("Approve a transfer whose destination branch is missing/inactive: rejected"). Used a plain FK to `Branch` rather than porting Thosmamis's generic `content_type`/`object_id` relation — the generic relation is only ever pointed at `Branch` in the source, so the extra indirection buys nothing here.
- **Deposit/transfer request *creation* follows `design.md`'s own permission matrix (Owner/Admin/HOD/Finance, or staff authorized on the specific branch) rather than Thosmamis's stricter `_is_branch_finance_user` check** (which excludes plain authorized staff entirely). This is a real divergence from the system being ported, made deliberately: creation is the low-risk half of the flow (nothing moves until a separate Finance-HOD approval), and `design.md` had already documented the broader rule during the original audit — narrowing it back to Thosmamis's rule would be silently overriding an existing design decision, not "porting faithfully." Approval itself stays exactly as strict as Thosmamis (`IsHeadOfFinance` only, see below).
- **Both branches locked on transfer approval, not just the source — a correctness fix, not a straight port.** Reading Thosmamis's actual `BranchTransactionApprovalView` (lines ~1208–1317) to port it, found that it locks the source branch with `select_for_update()` but credits the destination branch via a plain read-then-write with no lock at all (`dest_after = dest_before + amount; setattr(...); save(update_fields=[field])`). That's a genuine lost-update race: two transfers landing on the same destination branch concurrently could have one credit silently overwrite the other, since neither read locked the row it was about to write. `design.md`'s own edge-case list and `RULES.md` §5 both call for concurrency-safety on shared balances generically, not "only for the specific field Thosmamis happened to lock" — so this was fixed here: both source and destination are locked together, in a fixed ascending-id order (to prevent a deadlock where two transfers between the same branch pair lock in opposite order). Verified under real concurrent threads, not just reasoned about — see the two `transaction=True` tests in `apps/branches/tests/test_transaction.py`.
- **Concurrent-deposit-approval locking, not just concurrent-transfer.** `design.md`'s explicit concurrency requirement only mentioned transfers, but two deposits approved concurrently against the same branch/currency have the exact same lost-update shape (read balance, compute new value, write) if the branch row isn't locked first. Locked it for deposits too, for the same reason as the transfer fix above — this is the general "shared balance" concern `RULES.md` §5 describes, not a transfer-specific one.
- **`daily-balance` computed on the fly from `BranchTransaction.balance_after`, not a new persisted `BranchDailyBalance` model.** Thosmamis has a whole separate snapshot model + Celery task + reconciliation fields for this; none of that is in `design.md`'s actual API surface table (§1), which only lists the two read endpoints (`daily-balance`, `balances-summary`) this phase implements. Every number the computed version needs already exists on `BranchTransaction` rows created by the approval flow — a second persisted snapshot table would just be a second place for the same number to drift out of sync, for a feature `design.md` didn't actually ask for at that depth.
- **Test-environment note, not a design decision, but worth recording so the next person doesn't re-diagnose it**: `pytest.mark.django_db(transaction=True)` tests in this repo fail at teardown (not in the test body) with a Postgres `FeatureNotSupported: cannot truncate a table referenced in a foreign key constraint` error, because tenant-app tables (e.g. `fleet.Vehicle`) hold an FK to the shared-schema `accounts.User`, and Django's default transactional-test flush doesn't pass `allow_cascade`. This is structural to the shared/tenant schema split and will hit *any* future `transaction=True` test in this repo, not just these two. Fixed by passing `available_apps=<all installed app names>` on the marker (Django's own documented switch for `allow_cascade=True` on that teardown flush) — passing the *full* app list rather than a real subset means `apps.set_available_apps()` doesn't actually restrict anything, it just flips the cascade flag. See `apps/branches/tests/test_transaction.py`'s module-level comment.

**What was built:**
- `apps/branches/models/transaction.py`: `BranchTransaction`.
- `apps/branches/currency.py`: alias→canonical currency normalization for incoming requests (separate from `Branch.CURRENCY_BALANCE_FIELD_MAP`, which resolves an already-stored currency to a balance field).
- `apps/branches/permissions.py`: `can_request_branch_transaction()`, `can_view_all_branch_balances()`.
- `apps/branches/views/branch.py`: `deposits`/`transfers`/`transactions` (+ CSV export)/`daily_balance`/`balances_summary` actions on `BranchViewSet`.
- `apps/branches/views/transaction.py`: `BranchTransactionViewSet` (`approve`/`reject`, `IsHeadOfFinance`-gated).
- `apps/branches/tests/test_transaction.py`: 24 tests — approve/reject correctness (before/after snapshots, balance-untouched-on-reject), insufficient-balance and inactive-destination rejection, non-pending-transaction 404, permission denial for non-Head-of-Finance, deposit/transfer request creation (including currency-alias normalization and unauthorized-staff denial), and two real multi-threaded concurrency tests.

**Verification:** Full suite — 50 passed (26 from Phase A + 12 from Phase B's `test_branch.py` + 12 new in `test_transaction.py`), 0 regressions, 0 skips.

**Next steps:** Module 1 Phases B and C are both done — this unblocks Module 8's Phase 0 (fund-validation), which was hard-blocked on both. Per `README.md`'s phasing note, Module 8's Phase 0 should be picked up next, coordinated with this work rather than as an independent module. Phase D (Department/JobCategory + fuller auth/user management) is also now unblocked (only depended on Phase A) and can proceed independently/in parallel per `rules.md`.

---

### 2026-08-09 — Phase B (Branch model + access control) implemented

**Who/what:** agent, same continuous session as Phase A. User confirmed the currency-set gate (`rules.md`: "confirm the exact currency set with the business before Phase B") via a direct question: TZS/USD/ZMW, aliases included, matching Thosmamis exactly.

**Decisions made this phase:**
- **New `apps.branches` TENANT_APPS app**, not `apps.accounts` (which is SHARED_APPS) — per `architecture.md` §4's original flag that this decision needed to be made explicitly. `Branch` and `BranchAuthorization` live there.
- **`BranchAuthorization` junction model instead of a `User.authorized_branches` M2M.** This is a real deviation from what `phases.md` literally specified, discovered during implementation: a M2M field declared on the shared-schema `User` model would need its through-table in the public schema, but that table would hold `branch_id` values meaningful only relative to whatever tenant schema happens to be active — there's no schema qualifier pinning the FK to one tenant. That's not just "needs a tenant filter," it's structurally unable to guarantee isolation. Putting the junction table in `apps.branches` instead (tenant-scoped, like `Branch` itself) closes this the same way `Branch` itself is isolated — physically separate tables per tenant, not a shared table filtered by a tenant column. `User.can_operate_in_branch()` / `get_accessible_branches()` keep the exact method names and behavior `phases.md` asked for; only the underlying storage differs. Documented in `architecture.md` §4 and `design.md` §4.
- **Balance fields are read-only on `BranchSerializer`.** Not asked for explicitly, but a direct consequence of Phase C not existing yet: if balances were writable via `PATCH /branches/<id>/`, that would be a second, ungated way to move money that bypasses the entire Finance-HOD approval flow this module exists to enforce. Closing that door now rather than opening it and closing it in Phase C.
- **`Branch.update_balance()` does not lock its own row.** Deliberately left to the caller (documented in the method's docstring) — Phase C's approval view needs to lock the row *before* reading the balance it's about to compare against (see `design.md` §3's "must lock the source branch row" rule), and a method that silently locked internally would either double-lock or give the caller a false sense that locking was already handled.

**What was built:**
- `apps/branches/`: new app (`models/branch.py`, `models/authorization.py`, `exceptions.py`, `admin.py`, `serializers/branch.py`, `views/branch.py`, `urls.py`), registered in `TENANT_APPS` (`freightbase/settings/base.py`) and mounted at `/api/v1/` in `freightbase/urls.py`.
- `apps/accounts/models/user.py`: `User.can_operate_in_branch(branch)` and `get_accessible_branches()`.
- `apps/branches/tests/test_branch.py`: 12 tests — balance helpers (including alias resolution and the insufficient-balance rejection leaving the balance untouched), access-control positive/negative/platform-admin-bypass cases, and two cross-tenant-isolation tests that deliberately reuse the same `branch_code` in two different tenant schemas to prove isolation is structural (separate tables), not just filtered.

**Verification:** Full suite — 38 passed (26 from Phase A + 12 new), 0 regressions. No new tenant rows existed in the dev DB before this session, so no migration-of-existing-tenant-data concern; `apps.branches`' migration will apply automatically to any new tenant schema going forward (`auto_create_schema=True`).

**Next steps:** Phase C (`BranchTransaction` ledger) is next — per `rules.md`, land it in the same session/sequential PRs as this phase, since Module 8's Phase 0 (cash-management fund validation) is hard-blocked on *both* Phase B and Phase C, not just this one.

---

### 2026-08-09 — Phase A (role-permission layer) implemented

**Who/what:** agent, same-day continuation of the initial audit below. Re-ran the RULES.md §1 re-verification pass before writing code (same day as the audit, but the phase checklist's git-log/spot-check items were still explicitly unchecked, so treated as not-yet-done rather than assumed-fine).

**Re-verification pass (RULES.md §1):**
- `git log --oneline -- apps/accounts` in both repos: Thosmamis's most recent accounts-relevant commit predates the audit; Freightbase's most recent commit (`cf66981`, in-app notifications) doesn't touch `apps/accounts`. Nothing changed since the audit.
- Spot-checked: Thosmamis `core/permissions.py` in full (confirmed `IsMDorHOD`, `IsAccountant`, `IsMDorHODorTransportationManager`, and ~20 other permission classes exist and behave as the doc described — job_title-based, not permission-based, for the archetype-relevant ones); Thosmamis `apps/accounts/models/user.py` (confirmed `is_hod`/`is_md`/`is_finance`/`is_head_of_finance`/`JOB_TITLE_CHOICES` exactly as characterized); Thosmamis `apps/accounts/views/organization_views.py::BranchTransactionApprovalView` (confirmed the inline `is_head_of_finance()` gate, not a separate permission class, for the approve/reject endpoint specifically); Freightbase `apps/accounts/models/membership.py` and `apps/accounts/views/team.py` (confirmed `Membership.ROLE_CHOICES` was exactly `owner`/`admin`/`staff`/`viewer` with no archetype concept, and `TeamMemberView.patch()`'s last-owner-protection pattern, before adding to it). All of the existing doc's claims held up — no corrections needed.
- Note for next time: my first grep for the Thosmamis permission classes only searched `apps/`, not the repo root, and came back empty — a false "these don't exist as classes" scare that a wider grep (`core/permissions.py`) immediately resolved. Search the whole repo, not just the app directories, before concluding something's absent.

**Decisions made this phase:**
- **`Membership.archetype`, not overloading `role`.** Went with the "new field" option `phases.md` explicitly left open, not folding archetypes into `ROLE_CHOICES`. Reason: `design.md`'s permission matrix says Owner/Admin get transaction-approval "unless also Head of Finance" — that phrasing only makes sense if a person can hold a workspace role and an operational archetype simultaneously (e.g. owner *and* finance), which a single-select role field can't represent. `role` keeps governing workspace/team/billing management (unchanged); `archetype` (`none`/`hod`/`finance`) governs approval authority, mirroring Thosmamis's job_title dimension. Documented in `design.md` §4.
- **`is_head_of_finance(tenant)` == `archetype == 'finance'`, full stop.** Thosmamis derives this from HOD-of-Finance-department (`is_hod()` AND `department.code in ('FIN','FINANCE')`) — a two-dimensional check. Freightbase has no Department model yet (that's Phase D) and rules.md already scoped archetypes down to a fixed set for launch, so the finance archetype directly carries head-of-finance authority rather than requiring a second department check. This is the launch-scope simplification rules.md anticipated, not an accidental weakening — Owner/Admin still get nothing for free.
- **MD-equivalent == `role == 'owner'`.** Freightbase has no separate "MD" concept; Owner is the workspace's top authority and the natural analogue.
- **`IsOwnerOrHOD` includes `role == 'admin'`**, unlike Thosmamis's `IsMDorHOD` (MD/HOD only, no "admin" concept in a single-tenant system). Freightbase already treats owner/admin as one management tier elsewhere (`TeamView._is_admin`), so excluding admin here would be a new, undocumented distinction rather than a port.
- **Platform admins (`User.is_platform_admin`) bypass all three new permission classes**, matching the existing bypass in `IsTenantMember` and Thosmamis's superuser-bypass convention (`_is_elevated_user`) — a platform-support escape hatch, not a weakening of the tenant-facing rule.
- **`archetype` is settable via the existing `TeamMemberView.patch()`**, not a new endpoint — same owner/admin-only gate that already manages `role`, extended with one more field and a choice-validity check.

**What was built:**
- `apps/accounts/models/membership.py`: `Membership.archetype` field + migration `0004_membership_archetype`.
- `apps/accounts/models/user.py`: `User.is_md/is_hod/is_finance/is_head_of_finance(tenant)`, each resolving a fresh tenant-scoped `Membership` lookup via `_membership_for(tenant)` — no caching, no global check.
- `apps/core/permissions.py`: `IsOwnerOrHOD`, `IsFinance`, `IsHeadOfFinance`, plus a shared `_active_membership(request)` helper.
- `apps/accounts/admin.py`, `apps/accounts/serializers/team.py`, `apps/accounts/views/team.py`: surfaced `archetype` alongside the existing `role` management flow.
- `apps/accounts/tests/test_role_permissions.py`: 18 tests — positive/negative per method and permission class, suspended-membership denial, no-membership denial, cross-tenant isolation at both the model-method and permission-class level, unauthenticated/missing-tenant denial, platform-admin bypass.
- `architecture.md` §3 (role-permission-check block) and `design.md` §4 updated with the concrete field names and Thosmamis→Freightbase mapping table.

**Verification:** Full suite (`pytest` at repo root, not just the new file) — 26 passed (8 pre-existing + 18 new), 0 failures, 0 regressions. Local dev env stood up for this session: venv + `requirements/development.txt`, `.env` pointing at the pre-existing local `freightbase` Postgres DB (not Docker — Docker isn't installed on this machine; used the native `psql` install instead), `migrate_schemas --shared` applied cleanly including the new migration.

**Next steps:** Phase B (Branch model) is now unblocked. Per `rules.md`, coordinate Phase B's timing with Module 8's Phase 0 (fund-validation) rather than building Branch in isolation.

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

## 2026-08-11 — Phase E: leave requests + Client 360 ownership resolved

**Who/what:** same agent session that had just finished Module 2 Phase B (Client 360), which was Phase E's own blocking dependency. Picked up per the master build order's re-verification step.

**What was checked:** Read Thosmamis's `apps/accounts/models/leave_request.py` and `views/leave_request_views.py` in full.

**What was found:** `LeaveRequest.mark_as_paid()` hardcodes `currency = 'TZS'` when debiting the branch (`leave_request.py:197`), with its own comment admitting this ("Default currency, can be made dynamic") — a real, live gap, not something this session misread. `LeaveRequest` has no `currency` field there at all.

**Decisions made:**
- `LeaveRequest` built in `apps.finance`, not `apps.accounts` — Freightbase's `apps.accounts` is `SHARED_APPS` (public schema), and a per-tenant record referencing a tenant-scoped `Branch` cannot live there. Reuses `apps.finance`'s existing `Salary`/`Loan`/`AdvanceSalaryRequest` patterns exactly (real branch debit, role-permission reuse). See `rules.md`.
- Added a real `currency` field, fixing the hardcoded-TZS gap rather than porting it.
- Client 360 ownership: resolved to Module 2 (already built there in its own Phase B, 2026-08-11).

**Next steps:** Module 1 is now feature-complete for its documented scope (Phases A–E all done). Per the master build order, Module 6 (Fuel Management) is next.

## 2026-11-14 — Read-side additions for the branch pages

**Re-verification:** read Thosmamis's `BranchDetails.tsx`, `Transactions.tsx` and `DailyBranchBalances.tsx` against this module's serializers and views.

**Built (read only — no change to how money moves):** `BranchSerializer` adds `manager_name`, `parent_branch_name`, `sub_branches_count`, `authorized_users_count` (annotated on list/detail). `BranchTransactionSerializer` adds branch and people names. New `GET /branches/daily-balances/`: one row per branch and day, closing balance per currency carried forward, money in/out per currency — derived from approved transactions, same source as the single-branch `daily-balance` action, so there is still no separate snapshot table to drift.

**Not ported from Thosmamis:** payment method on branch transactions, balance adjustments, the stored daily snapshot with its Reconciled flag, and the balance check. None exist in this module's model.

Tests: `test_branch_pages.py` (4), including staff scoping and a cross-tenant check.

## 2026-11-15 — Payment method on branch transactions

**Built:** `BranchTransaction.payment_method` (cash / bank / mobile / cheque), migration `0007_branchtransaction_payment_method`. Set explicitly from the payment being recorded at every creation site that knows it (cash request, bulk payment charges, salary, salary bulk charges, loan, leave, deposits and transfers via the API); reversals copy the original's; transfer-in copies the transfer's; anything else defaults in `save()` (`external_payment` → bank, otherwise cash). The backfill uses the type, refined by a paying cash request's `preferred_payment_method` where it fits (mobile for a branch debit, cheque for a bank payment), then copies onto reversals — verified forward and back on sample rows. The historical method of a cash request payment was never stored, so a bank/cheque or cash/mobile split before this migration is a best guess.

`GET /branch-transactions/<id>/` uses `BranchTransactionDetailSerializer`: principal, fee, and the source (a cash request with its figures and people, like Thosmamis's "Paid request" panel). Not on the list, so no query per row.

Tests: added to `test_branch_pages.py` (method for each of cash / mobile / bank / cheque and its reversal, deposit and transfer method including transfer-in, details of the paid request).

## 2026-11-15 — Balance effect, and a snapshot on every balance move

**Why:** the branch transactions page showed a net that didn't add up to the balances. Two causes: (1) the page counted every `reversal` as money in, but reversing a bank/cheque payment never touched the balance (the payment hadn't either); (2) a branch's opening balance (seeded, or set outside the app) has no transaction, so the net can never include it. Separately, reversals, bulk-payment charges and fuel-provider top-ups/repayments moved the balance without recording `balance_before`/`balance_after`, so the daily closing balance skipped them.

**Built:** `BranchTransaction.balance_effect` (`in` / `out` / `none`), read off the snapshot when there is one, else the type, with a reversal decided by the payment it undid; exposed on the list (`reverses` is select_related, no extra query). Every balance-moving creation site now records its snapshot (cash request reversals ×2, bulk payment charges and their reversal, salary reversal, salary bulk charges and their reversal, fuel provider deposit and credit repayment). `daily_balances` classifies in/out the same way. Migration `0008_backfill_balance_snapshots` fills missing snapshots by walking each branch/currency back from today's balance, re-anchoring on every row that already has one; existing snapshots are never changed.

**Invariant:** over a branch's whole history, opening + Σin − Σout = balance. The frontend shows Opening / In / Out / Net / Balance now on the All tab with no search; filtered views show movement only.

Tests: `test_branch_pages.py` — balance effect and snapshots on cash and bank reversals with the opening + net = balance check; the backfill walk.


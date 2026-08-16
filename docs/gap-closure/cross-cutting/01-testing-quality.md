# Cross-Cutting: Testing & Quality

**Status:** 🔴 Critical gap — highest-risk item in the whole codebase
**Owner:** _unassigned_

## Why this is P0

The entire Freightbase backend currently has one test file: `apps/core/test_smoke.py`. Thosmamis, by comparison, has per-app test files across most modules (`apps/*/tests.py`, plus dedicated files like `test_cash_request_cancel.py`, `test_trip_additional_charges.py`, `test_vehicle_service_payment.py`, `test_customer_outstanding.py`).

Freightbase's core value proposition over Thosmamis is tenant isolation (schema-per-tenant, subdomain-resolved). That is exactly the kind of guarantee that silently breaks under refactoring without regression tests — a leak here isn't a UI bug, it's one tenant reading another tenant's clearance files, invoices, or client lists. This needs coverage before module surface area grows further.

`pytest.ini` and `freightbase/settings/testing.py` already exist, so the harness is set up — it's just unused.

## Gap list

| Area | Current state | Needed |
|---|---|---|
| Tenant isolation | No tests | Tests proving tenant A's request never returns tenant B's rows, for every tenant-scoped model |
| `IsTenantMember` permission | No tests | Tests for: valid member, non-member with valid token, member of a *different* tenant hitting this subdomain, platform admin override |
| `HasEntitlement` permission | No tests | Tests per plan tier: entitlement granted by plan, denied when plan lacks it, `TenantEntitlementOverride` overriding either way |
| Billing/subscription lifecycle | No tests | Trial → active → past_due → limited → cancelled transitions; `change_plan` service |
| Tenant provisioning | No tests | `provision_tenant` command creates isolated schema correctly; duplicate subdomain rejected; `check-subdomain` endpoint logic |
| Per-module business logic | No tests | See each module doc's "Tests" checklist item — every ported model/service needs at least the equivalent of its Thosmamis test if one exists |
| CI enforcement | GitHub Actions workflow exists (`ci-cd.yml`) but likely doesn't gate merges on test pass given near-zero tests | Confirm CI runs `pytest` and fails the build on red; add coverage reporting |

## Implementation checklist

**Phase A — Harness & tenant-boundary tests (do first, blocks nothing else)**
- [ ] Confirm `pytest --reuse-db` works locally and in CI against a real Postgres (django-tenants requires Postgres, not SQLite)
- [ ] Add a `tests/factories.py` (or per-app `tests/factories.py`) using `factory_boy` or plain fixtures for Tenant, Domain, Membership, User — used by every module's tests
- [ ] Write `apps/tenants/tests/test_isolation.py`: create two tenants, create a row of the same model type in each, assert cross-tenant queries return nothing
- [ ] Write `apps/core/tests/test_permissions.py` for `IsTenantMember` and `HasEntitlement` covering the matrix above
- [ ] Write `apps/billing/tests/test_subscription.py` for lifecycle transitions and `change_plan`
- [ ] Write `apps/tenants/tests/test_provisioning.py` for `provision_tenant` and subdomain collision handling

**Phase B — Per-module regression tests**
- [ ] Bond: port/adapt the closest Thosmamis bond tests
- [ ] Cash: port/adapt `test_cash_request_cancel.py` logic
- [ ] Each subsequent module ported gets tests as part of its own PR — this is now a standing requirement, not a follow-up task (see module doc templates)

**Phase C — CI gate**
- [ ] Confirm `.github/workflows/ci-cd.yml` runs `pytest` against a Postgres service container
- [ ] Make test failure block merge (branch protection rule on `main`)
- [ ] Add `pytest --cov=apps --cov-report=term-missing` and set a minimum coverage threshold (start low, e.g. 40%, ratchet up as modules get ported)

## Acceptance criteria
- [ ] A deliberate cross-tenant query bug introduced in a scratch branch is caught by the isolation test suite before merge
- [ ] CI fails a PR that drops test coverage below the agreed threshold
- [ ] Every module doc's own test checklist items are satisfied before that module is marked 🟢 in the master tracker

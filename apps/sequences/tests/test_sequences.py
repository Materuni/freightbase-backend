"""Number sequences: one counter per document type and year, per tenant."""
import threading
import uuid

from django.apps import apps as django_apps
from django.db import connections, transaction
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.sequences import registry, services
from apps.sequences.models import NumberSequence
from apps.sequences.views import NumberSequenceDetailView, NumberSequenceListView
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]

KEY = "test_doc"
_used = {"value": 0}


@pytest.fixture(autouse=True)
def _test_spec():
    _used["value"] = 0
    registry.register(KEY, "Test documents", lambda year: _used["value"], lambda n, y: f"T-{n}/{y}")
    yield
    registry._SPECS.pop(KEY, None)


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_user(username, tenant, *, role="staff", archetype=None):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    extra = {"archetype": archetype} if archetype else {}
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active", **extra)
    return user


def take(key=KEY, year=2026):
    with transaction.atomic():
        return services.next_number(key, year)


def test_numbers_run_in_order_and_restart_each_year():
    tenant = make_tenant("t_seq_order")
    with schema_context(tenant.schema_name):
        assert [take(), take(), take()] == [1, 2, 3]
        assert take(year=2027) == 1
        assert take() == 4


def test_each_document_type_counts_on_its_own():
    tenant = make_tenant("t_seq_keys")
    with schema_context(tenant.schema_name):
        assert take() == 1
        assert take(key="other_doc") == 1
        assert take() == 2


def test_first_use_carries_on_from_numbers_already_on_rows():
    tenant = make_tenant("t_seq_seed")
    with schema_context(tenant.schema_name):
        _used["value"] = 41
        assert services.peek_next(KEY, 2026) == 42
        assert take() == 42
        assert take() == 43


def test_a_failed_save_does_not_skip_a_number():
    tenant = make_tenant("t_seq_rollback")
    with schema_context(tenant.schema_name):
        assert take() == 1
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                services.next_number(KEY, 2026)
                raise RuntimeError("the row using the number failed to save")
        assert take() == 2


def test_tenants_do_not_share_a_counter():
    tenant_a = make_tenant("t_seq_a")
    tenant_b = make_tenant("t_seq_b")
    with schema_context(tenant_a.schema_name):
        assert [take(), take()] == [1, 2]
    with schema_context(tenant_b.schema_name):
        assert take() == 1
        assert NumberSequence.objects.count() == 1


def test_set_next_moves_the_counter_and_refuses_a_used_number():
    tenant = make_tenant("t_seq_set")
    with schema_context(tenant.schema_name):
        services.set_next(KEY, 2026, 407)
        assert take() == 407
        _used["value"] = 407
        with pytest.raises(ValueError):
            services.set_next(KEY, 2026, 407)
        with pytest.raises(ValueError):
            services.set_next(KEY, 2026, 0)
        services.set_next(KEY, 2026, 500)
        assert take() == 500


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_requests_never_get_the_same_number():
    tenant = make_tenant("t_seq_race")
    workers = 6
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(workers)

    def worker():
        barrier.wait()
        try:
            with schema_context(tenant.schema_name):
                for _ in range(5):
                    number = take()
                    with lock:
                        results.append(number)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == list(range(1, workers * 5 + 1))


# -- API ------------------------------------------------------------------

def _call(view_cls, method, user, tenant, data=None, **kwargs):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return view_cls.as_view()(req, **kwargs)


def test_list_shows_the_next_number_for_each_document_type():
    tenant = make_tenant("t_seq_api_list")
    user = make_user(f"u_{uuid.uuid4().hex[:6]}", tenant)
    with schema_context(tenant.schema_name):
        take(year=services.current_year())
        resp = _call(NumberSequenceListView, "get", user, tenant)
    assert resp.status_code == 200
    row = next(r for r in resp.data if r["key"] == KEY)
    year = services.current_year()
    assert row["next_number"] == 2
    assert row["next_formatted"] == f"T-2/{year}"


def test_only_owner_admin_or_hod_may_set_the_next_number():
    tenant = make_tenant("t_seq_api_perm")
    staff = make_user(f"s_{uuid.uuid4().hex[:6]}", tenant, role="staff")
    owner = make_user(f"o_{uuid.uuid4().hex[:6]}", tenant, role="owner")
    with schema_context(tenant.schema_name):
        denied = _call(NumberSequenceDetailView, "patch", staff, tenant, {"next_number": 300}, key=KEY)
        assert denied.status_code == 403
        ok = _call(NumberSequenceDetailView, "patch", owner, tenant, {"next_number": 300, "year": 2026}, key=KEY)
        assert ok.status_code == 200
        assert ok.data["next_number"] == 300
        assert take() == 300


def test_setting_a_used_number_or_unknown_type_is_refused():
    tenant = make_tenant("t_seq_api_bad")
    owner = make_user(f"o_{uuid.uuid4().hex[:6]}", tenant, role="owner")
    with schema_context(tenant.schema_name):
        _used["value"] = 12
        used = _call(NumberSequenceDetailView, "patch", owner, tenant, {"next_number": 12, "year": 2026}, key=KEY)
        assert used.status_code == 400
        missing = _call(NumberSequenceDetailView, "patch", owner, tenant, {"next_number": 5}, key="nope")
        assert missing.status_code == 404


def test_a_member_of_another_tenant_is_refused():
    tenant_a = make_tenant("t_seq_iso_a")
    tenant_b = make_tenant("t_seq_iso_b")
    outsider = make_user(f"x_{uuid.uuid4().hex[:6]}", tenant_b, role="owner")
    with schema_context(tenant_a.schema_name):
        resp = _call(NumberSequenceListView, "get", outsider, tenant_a)
    assert resp.status_code == 403


# -- "CR-2026-0001"-style numbers -----------------------------------------

def test_prefixed_numbers_pass_9999_and_count_deleted_rows():
    """Cash requests stand in for the six models numbered this way. Sorting
    the text put CR-…-9999 after CR-…-10000, and only rows not deleted were
    looked at; the counter has neither problem."""
    from decimal import Decimal

    from apps.cash.models import CashRequest
    from apps.sequences.prefixed import format_prefixed

    tenant = make_tenant("t_seq_prefixed")
    user = make_user(f"p_{uuid.uuid4().hex[:6]}", tenant)
    year = services.current_year()
    with schema_context(tenant.schema_name):
        def make():
            return CashRequest.objects.create(
                requested_by=user, amount_requested=Decimal("100"), description="Test",
            )

        first = make()
        assert first.request_number == f"CR-{year}-0001"
        services.set_next("cash_request", year, 9999)
        a, b = make(), make()
        assert [a.request_number, b.request_number] == [f"CR-{year}-9999", f"CR-{year}-10000"]
        b.soft_delete()
        assert make().request_number == format_prefixed("CR", 10001, year)


def test_prefixed_counter_starts_from_rows_made_before_it_existed():
    from decimal import Decimal

    from apps.cash.models import CashRequest

    tenant = make_tenant("t_seq_prefixed_seed")
    user = make_user(f"q_{uuid.uuid4().hex[:6]}", tenant)
    year = services.current_year()
    with schema_context(tenant.schema_name):
        CashRequest.objects.create(
            requested_by=user, amount_requested=Decimal("100"), description="Old", request_number=f"CR-{year}-0412",
        )
        assert NumberSequence.objects.filter(key="cash_request").count() == 0
        new = CashRequest.objects.create(requested_by=user, amount_requested=Decimal("100"), description="New")
        assert new.request_number == f"CR-{year}-0413"

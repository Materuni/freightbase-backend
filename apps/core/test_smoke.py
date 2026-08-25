"""Fast platform-level checks: URL wiring, handoff expiry, dynamic plan seeding."""
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone


def test_django_admin_is_reachable_on_both_urlconfs():
    """Regression: admin/ was only ever mounted on urls_public.py. Since
    Django admin operates on whatever schema TenantMainMiddleware has
    switched to, and the apex always resolves to 'public', every tenant-app
    model (bond, cash, letters, documents, notifications, transportation,
    clearance, directory, fleet, finance, fuel — all correctly registered in
    their own admin.py) was structurally unreachable: there was no
    tenant-schema URL that ever served the admin at all."""
    assert reverse("admin:index", urlconf="freightbase.urls_public") == "/admin/"
    assert reverse("admin:index", urlconf="freightbase.urls") == "/admin/"


def test_public_and_tenant_urlconfs_wired():
    assert reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public").endswith("/register/")
    assert reverse("accounts_public:resolve_workspace", urlconf="freightbase.urls_public").endswith("/resolve/")
    assert reverse("accounts_public:invite_preview", urlconf="freightbase.urls_public").endswith("/invite/")
    assert reverse("accounts_public:invite_accept", urlconf="freightbase.urls_public").endswith("/invite/accept/")
    assert reverse("accounts:invite_preview", urlconf="freightbase.urls").endswith("/invite/")
    assert reverse("accounts:invite_accept", urlconf="freightbase.urls").endswith("/invite/accept/")
    assert reverse("accounts:handoff_login", urlconf="freightbase.urls").endswith("/handoff/")
    assert reverse("billing:subscription", urlconf="freightbase.urls").endswith("/subscription/")
    assert reverse("notifications:list", urlconf="freightbase.urls").endswith("/notifications/")
    assert reverse("notifications:read_all", urlconf="freightbase.urls").endswith("/read-all/")
    assert reverse("bond:inbond_file-list", urlconf="freightbase.urls").endswith("/in-bond-files/")
    assert reverse("bond:chassis_unit-release", urlconf="freightbase.urls", args=["x"]).endswith("/release/")
    assert reverse("cash:cash_request-list", urlconf="freightbase.urls").endswith("/cash-requests/")
    assert reverse("cash:cash_request-approve", urlconf="freightbase.urls", args=["x"]).endswith("/approve/")
    assert reverse("documents:document-list", urlconf="freightbase.urls").endswith("/documents/")
    assert reverse("documents:document-download", urlconf="freightbase.urls", args=["x"]).endswith("/download/")
    assert reverse("clearance:clearance_file-start-workflow", urlconf="freightbase.urls", args=["x"]).endswith("/start_workflow/")
    assert reverse("clearance:clearance_file-advance", urlconf="freightbase.urls", args=["x"]).endswith("/advance/")
    assert reverse("letters:letter-list", urlconf="freightbase.urls").endswith("/letters/")
    assert reverse("letters:letter-approve", urlconf="freightbase.urls", args=["x"]).endswith("/approve/")
    assert reverse("analytics:report_types", urlconf="freightbase.urls").endswith("/report-types/")
    assert reverse("analytics:report_job-list", urlconf="freightbase.urls").endswith("/reports/")


def test_report_registry_builders_are_all_callable():
    """Every registered report type must resolve to a real (headers, rows)
    builder that accepts a filters dict — a typo'd registry entry would only
    surface when someone actually requests that report."""
    from apps.analytics.registry import REPORT_TYPES

    assert len(REPORT_TYPES) > 0
    for report_id, (name, builder, meta) in REPORT_TYPES.items():
        assert callable(builder), f"{report_id} builder is not callable"
        assert isinstance(name, str) and name
        assert isinstance(meta, dict)


@pytest.mark.django_db
def test_report_filter_helper_actually_filters():
    """Regression: filters_json was stored on ReportJob but every builder
    ignored it — a date/status filter in the request had zero effect on the
    generated CSV. Verified against a real (shared-schema) queryset, since
    the report builders themselves need a tenant schema the test suite
    doesn't set up."""
    from apps.analytics.registry import _apply
    from apps.billing.models import Plan
    from django.core.management import call_command

    call_command("seed_plans")
    total = Plan.objects.count()
    assert total > 0

    matching_none = _apply(Plan.objects.all(), {"status": "__no_such_status__"}, status_field="status")
    assert matching_none.count() == 0

    unfiltered = _apply(Plan.objects.all(), {}, status_field="status")
    assert unfiltered.count() == total


def test_letter_date_default_is_a_date_not_a_datetime():
    """Regression: letter_date is a DateField but once had default=timezone.now
    (returns a datetime) — DRF's DateField.to_representation asserts the type
    and crashes on every create response. isinstance check catches what
    `manage.py check` doesn't: a callable-default type mismatch."""
    import datetime
    from apps.letters.models import Letter

    default_value = Letter._meta.get_field("letter_date").default()
    assert type(default_value) is datetime.date


@pytest.mark.django_db
def test_document_serializer_has_no_redundant_source():
    """Regression: DocumentSerializer previously crashed every request with
    AssertionError('redundant source=...') from a field whose source matched
    its own name — DRF only catches this at serialization time, not import
    time, so it needs a real request/response round trip to catch."""
    from django.contrib.contenttypes.models import ContentType
    from rest_framework.test import APIRequestFactory
    from apps.documents.serializers import DocumentSerializer
    from apps.documents.models import Document

    doc = Document(content_type=ContentType.objects.get_for_model(Document), object_id="x", original_filename="f.txt")
    factory = APIRequestFactory()
    request = factory.get("/api/v1/documents/")
    serializer = DocumentSerializer(doc, context={"request": request})
    serializer.data  # must not raise


def test_login_handoff_expiry_window():
    from apps.accounts.models import LoginHandoff

    live = LoginHandoff(expires_at=timezone.now() + timedelta(minutes=2))
    assert live.is_valid
    stale = LoginHandoff(expires_at=timezone.now() - timedelta(seconds=1))
    assert not stale.is_valid


@pytest.mark.django_db
def test_seed_plans_is_idempotent():
    from apps.billing.models import Plan, Entitlement

    call_command("seed_plans")
    call_command("seed_plans")  # second run must not duplicate
    assert Plan.objects.count() == 3
    assert set(Plan.objects.values_list("code", flat=True)) == {"starter", "growth", "enterprise"}
    assert Entitlement.objects.count() == 6


def test_workspace_not_ready_payload_is_machine_readable():
    from rest_framework.views import exception_handler
    from apps.core.exceptions import WorkspaceNotReady

    for status in ("pending", "failed"):
        resp = exception_handler(WorkspaceNotReady(schema_status=status), {})
        assert resp is not None
        assert resp.status_code == 503
        assert resp.data["code"] == "workspace_not_ready"
        assert resp.data["schema_status"] == status
        assert resp.data["detail"]

"""The invoices list as a billing page: what each invoice is for, finding it
by that, the Outstanding / Overdue tabs, and what clients owe per currency."""
import uuid
from datetime import date, timedelta
from unittest import mock
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.clearance.models import ClearanceFile
from apps.directory.models import Client
from apps.finance.models import Invoice
from apps.finance.views.invoices import InvoiceViewSet
from apps.tenants.models import Tenant
from apps.transportation.models import Trip

pytestmark = pytest.mark.django_db


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_user(tenant):
    name = f"u{uuid.uuid4().hex[:8]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="staff", status="active")
    return user


def make_invoice(client, **kwargs):
    defaults = dict(client=client, invoice_date=date.today(), due_date=date.today() + timedelta(days=30),
                    invoice_status="sent", total_amount=Decimal("100"))
    defaults.update(kwargs)
    return Invoice.objects.create(**defaults)


def get(action, user, tenant, params=None):
    req = APIRequestFactory().get("/", params or {})
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = InvoiceViewSet.as_view({"get": action})(req)
    assert resp.status_code == 200, resp.data
    return resp.data


def rows(data):
    return data["results"] if isinstance(data, dict) else data


def test_an_invoice_carries_the_number_of_the_file_or_trip_it_bills():
    tenant = make_tenant("t_bill_refs")
    user = make_user(tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Imports")
        file = ClearanceFile.objects.create(client=client)
        trip = Trip.objects.create(client=client, origin="Dar", destination="Lusaka")
        for_file = make_invoice(client, invoice_type="clearance", clearance_file=file)
        for_trip = make_invoice(client, invoice_type="transport", trip=trip)
        other = make_invoice(client, invoice_type="other")
        by_id = {r["id"]: r for r in rows(get("list", user, tenant))}
        assert by_id[str(for_file.id)]["clearance_file_ref"] == file.file_ref
        assert by_id[str(for_file.id)]["trip_reference"] is None
        assert by_id[str(for_trip.id)]["trip_reference"] == trip.reference
        assert by_id[str(other.id)]["clearance_file_ref"] is None
        assert by_id[str(other.id)]["client_name"] == "Acme Imports"


def test_search_finds_an_invoice_by_file_number_trip_number_or_client():
    tenant = make_tenant("t_bill_search")
    user = make_user(tenant)
    with schema_context(tenant.schema_name):
        acme = Client.objects.create(name="Acme Imports")
        zed = Client.objects.create(name="Zed Haulage")
        file = ClearanceFile.objects.create(client=acme, file_number=406, file_year=2026)
        trip = Trip.objects.create(client=zed, origin="Dar", destination="Lusaka", trip_number=17, trip_year=2026)
        for_file = make_invoice(acme, clearance_file=file)
        for_trip = make_invoice(zed, invoice_type="transport", trip=trip)

        def found(term):
            return {r["id"] for r in rows(get("list", user, tenant, {"search": term}))}

        assert found("406/2026") == {str(for_file.id)}
        assert found("017/2026") == {str(for_trip.id)}
        assert found("zed") == {str(for_trip.id)}
        assert found(for_file.invoice_number) == {str(for_file.id)}


def test_outstanding_and_overdue_tabs():
    tenant = make_tenant("t_bill_tabs")
    user = make_user(tenant)
    yesterday = date.today() - timedelta(days=1)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        owed = make_invoice(client)
        late = make_invoice(client, due_date=yesterday, invoice_status="partially_paid", paid_amount=Decimal("40"))
        make_invoice(client, invoice_status="draft", due_date=yesterday)
        make_invoice(client, invoice_status="paid", paid_amount=Decimal("100"), due_date=yesterday)
        make_invoice(client, invoice_status="cancelled", due_date=yesterday)

        outstanding = rows(get("list", user, tenant, {"outstanding": "true"}))
        assert {r["id"] for r in outstanding} == {str(owed.id), str(late.id)}
        overdue = rows(get("list", user, tenant, {"overdue": "true"}))
        assert [r["id"] for r in overdue] == [str(late.id)]
        assert overdue[0]["is_overdue"] is True
        assert next(r for r in outstanding if r["id"] == str(owed.id))["is_overdue"] is False


def test_what_clients_owe_is_kept_per_currency():
    """Shillings and dollars are never added together, and the figures count
    the same invoices as the Outstanding and Overdue tabs."""
    tenant = make_tenant("t_bill_owed")
    user = make_user(tenant)
    yesterday = date.today() - timedelta(days=1)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        make_invoice(client, currency="TZS", total_amount=Decimal("1000000"))
        make_invoice(client, currency="TZS", total_amount=Decimal("500000"), paid_amount=Decimal("200000"),
                     invoice_status="partially_paid", due_date=yesterday)
        make_invoice(client, currency="USD", total_amount=Decimal("750.50"))
        make_invoice(client, currency="USD", total_amount=Decimal("900"), invoice_status="draft")
        make_invoice(client, currency="ZMW", total_amount=Decimal("50"), paid_amount=Decimal("50"), invoice_status="paid")

        owed = {r["currency"]: r for r in get("receivables", user, tenant)["by_currency"]}
        assert set(owed) == {"TZS", "USD"}
        assert Decimal(owed["TZS"]["outstanding"]) == Decimal("1300000")
        assert owed["TZS"]["invoices"] == 2
        assert Decimal(owed["TZS"]["overdue"]) == Decimal("300000")
        assert owed["TZS"]["overdue_invoices"] == 1
        assert Decimal(owed["USD"]["outstanding"]) == Decimal("750.50")
        assert Decimal(owed["USD"]["overdue"]) == 0


def test_another_tenants_invoices_are_not_counted():
    tenant_a = make_tenant("t_bill_iso_a")
    tenant_b = make_tenant("t_bill_iso_b")
    user_b = make_user(tenant_b)
    with schema_context(tenant_a.schema_name):
        make_invoice(Client.objects.create(name="Acme"))
    with schema_context(tenant_b.schema_name):
        assert get("receivables", user_b, tenant_b)["by_currency"] == []
        assert rows(get("list", user_b, tenant_b)) == []


def test_overdue_follows_the_local_date_not_utc():
    """At 01:00 in Dar es Salaam it is still yesterday in UTC. An invoice due
    yesterday (local) is overdue on the list row and on the Overdue tab alike."""
    from django.utils import timezone as tz
    from datetime import datetime

    tenant = make_tenant("t_bill_localdate")
    user = make_user(tenant)
    local_one_am = tz.make_aware(datetime(2026, 11, 15, 1, 0))      # 22:00 UTC on the 14th
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        due_yesterday = make_invoice(client, due_date=date(2026, 11, 14))
        with mock.patch("django.utils.timezone.now", return_value=local_one_am):
            assert due_yesterday.is_overdue() is True
            overdue = rows(get("list", user, tenant, {"overdue": "true"}))
            assert [r["id"] for r in overdue] == [str(due_yesterday.id)]
            assert overdue[0]["is_overdue"] is True


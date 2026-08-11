"""Module 2 / Phase B -- Client 360 overview: financial summary
(currency-broken-out), sub-list pagination, permission gating. Matches
Thosmamis's live `ClientOverviewView`/`client_overview_service.py`, now
that Modules 3, 4, and 5 (the aggregation sources) all have real depth."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.bond.models import InBondFile
from apps.clearance.models import ClearanceFile
from apps.directory.models import Client
from apps.directory.views.client_overview import ClientOverviewView
from apps.finance.models import Invoice
from apps.transportation.models import Trip
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def call_overview(user, tenant, client, query_string=""):
    req = APIRequestFactory().get(f"/?{query_string}")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return ClientOverviewView.as_view()(req, pk=str(client.id))


# -- permission gating ---------------------------------------------------

def test_owner_can_view_client_overview():
    tenant = make_tenant("t_c360_owner")
    owner = make_user("c360_owner1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        resp = call_overview(owner, tenant, client)
        assert resp.status_code == 200, resp.data


def test_finance_can_view_client_overview():
    tenant = make_tenant("t_c360_finance")
    finance_user = make_user("c360_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        resp = call_overview(finance_user, tenant, client)
        assert resp.status_code == 200, resp.data


def test_regular_staff_cannot_view_client_overview():
    tenant = make_tenant("t_c360_denied")
    staff = make_user("c360_staff1", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        resp = call_overview(staff, tenant, client)
        assert resp.status_code == 403


# -- financial summary, currency-broken-out ------------------------------

def test_financial_summary_never_sums_across_currencies():
    tenant = make_tenant("t_c360_currency")
    owner = make_user("c360_owner2", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        ClearanceFile.objects.create(
            client=client, currency="TZS", quotation_agreed=Decimal("1000000"),
            agency_fee=Decimal("50000"), debt_note=Decimal("0"),
        )
        ClearanceFile.objects.create(
            client=client, currency="USD", quotation_agreed=Decimal("500"),
            agency_fee=Decimal("20"), debt_note=Decimal("0"),
        )

        resp = call_overview(owner, tenant, client)
        assert resp.status_code == 200, resp.data
        clearance = resp.data["financial_summary"]["clearance"]
        assert Decimal(clearance["TZS"]["billed_total"]) == Decimal("1050000")
        assert Decimal(clearance["USD"]["billed_total"]) == Decimal("520")
        assert clearance["TZS"]["file_count"] == 1
        assert clearance["USD"]["file_count"] == 1


def test_cancelled_invoices_excluded_from_transportation_summary():
    tenant = make_tenant("t_c360_invoices")
    owner = make_user("c360_owner3", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        Invoice.objects.create(
            client=client, invoice_date=date.today(), currency="TZS",
            total_amount=Decimal("200000"), paid_amount=Decimal("100000"), invoice_status="partially_paid",
        )
        Invoice.objects.create(
            client=client, invoice_date=date.today(), currency="TZS",
            total_amount=Decimal("500000"), paid_amount=Decimal("0"), invoice_status="cancelled",
        )

        resp = call_overview(owner, tenant, client)
        transport = resp.data["financial_summary"]["transportation"]
        assert Decimal(transport["TZS"]["invoiced_total"]) == Decimal("200000")
        assert Decimal(transport["TZS"]["collected_total"]) == Decimal("100000")
        assert Decimal(transport["TZS"]["outstanding_total"]) == Decimal("100000")
        assert transport["TZS"]["invoice_count"] == 1


# -- sub-lists + pagination ------------------------------------------------

def test_clearance_status_breakdown_grouped_by_file_status():
    tenant = make_tenant("t_c360_status_breakdown")
    owner = make_user("c360_owner4", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        ClearanceFile.objects.create(client=client, currency="TZS", file_status="opened")
        ClearanceFile.objects.create(client=client, currency="TZS", file_status="opened")
        ClearanceFile.objects.create(client=client, currency="TZS", file_status="closed")

        resp = call_overview(owner, tenant, client)
        breakdown = resp.data["files"]["status_breakdown"]
        assert breakdown["opened"] == 2
        assert breakdown["closed"] == 1


def test_invoices_split_outstanding_vs_paid_or_cancelled():
    tenant = make_tenant("t_c360_invoice_split")
    owner = make_user("c360_owner5", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        Invoice.objects.create(client=client, invoice_date=date.today(), currency="TZS", total_amount=Decimal("100"), invoice_status="sent")
        Invoice.objects.create(client=client, invoice_date=date.today(), currency="TZS", total_amount=Decimal("100"), invoice_status="paid")

        resp = call_overview(owner, tenant, client)
        assert resp.data["invoices"]["outstanding"]["pagination"]["count"] == 1
        assert resp.data["invoices"]["paid_or_cancelled"]["pagination"]["count"] == 1


def test_files_sublist_paginates_independently():
    tenant = make_tenant("t_c360_pagination")
    owner = make_user("c360_owner6", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        for _ in range(5):
            ClearanceFile.objects.create(client=client, currency="TZS")

        resp = call_overview(owner, tenant, client, query_string="files_page_size=2&files_page=2")
        assert resp.status_code == 200, resp.data
        assert resp.data["files"]["pagination"]["count"] == 5
        assert resp.data["files"]["pagination"]["num_pages"] == 3
        assert resp.data["files"]["pagination"]["page"] == 2
        assert len(resp.data["files"]["results"]) == 2


def test_bond_files_reach_client_directly():
    tenant = make_tenant("t_c360_bond")
    owner = make_user("c360_owner7", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        InBondFile.objects.create(client=client, close_status="pending")
        InBondFile.objects.create(client=client, close_status="closed")

        resp = call_overview(owner, tenant, client)
        stats = resp.data["bond_files"]["stats"]
        assert stats["total"] == 2
        assert stats["pending"] == 1
        assert stats["closed"] == 1


def test_trips_included_in_overview():
    tenant = make_tenant("t_c360_trips")
    owner = make_user("c360_owner8", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme Ltd")
        Trip.objects.create(reference="TRP-C360-1", client=client, origin="Dar", destination="Lusaka")

        resp = call_overview(owner, tenant, client)
        assert resp.data["trips"]["pagination"]["count"] == 1


# -- cross-tenant isolation ---------------------------------------------------

def test_client_overview_isolated_across_tenants():
    tenant_a = make_tenant("t_c360_iso_a")
    tenant_b = make_tenant("t_c360_iso_b")
    owner_a = make_user("c360_iso_owner_a", tenant_a, role="owner")
    with schema_context(tenant_a.schema_name):
        client_a = Client.objects.create(name="Acme Ltd")
        ClearanceFile.objects.create(client=client_a, currency="TZS", quotation_agreed=Decimal("1000"))
        resp = call_overview(owner_a, tenant_a, client_a)
        assert resp.data["financial_summary"]["clearance"]["TZS"]["file_count"] == 1

    with schema_context(tenant_b.schema_name):
        assert Client.objects.count() == 0
        assert ClearanceFile.objects.count() == 0

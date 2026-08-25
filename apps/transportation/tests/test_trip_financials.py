"""Module 4 / Phase D -- trip financials & contracts: TripPayment,
TripAdditionalCharge (+ its mirrored InvoiceLineItem), ContractTermTemplate/
TripContractTerm, Destination, TransportationExpense. Matches Thosmamis's
live models (read in full against thosmamis_backend, the correct
reference repo)."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.cash.models import CashRequest
from apps.directory.models import Client
from apps.finance.models import Invoice, InvoiceLineItem, Payment
from apps.transportation.models import (
    ContractTermTemplate, Destination, TransportationExpense, Trip,
    TripAdditionalCharge, TripContractTerm, TripPayment,
)
from apps.transportation.views.charges import TripAdditionalChargeViewSet
from apps.transportation.views.contract_terms import ContractTermTemplateViewSet, TripContractTermViewSet
from apps.transportation.views.destinations import DestinationViewSet
from apps.transportation.views.expenses import TransportationExpenseViewSet
from apps.transportation.views.payments import TripPaymentViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_trip(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    defaults = dict(reference=f"TRP-{Trip.objects.count() + 1}", client=client, origin="Dar", destination="Lusaka")
    defaults.update(kwargs)
    return Trip.objects.create(**defaults)


def make_invoice(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Invoice Client")
    defaults = dict(client=client, invoice_date=date.today(), currency="TZS")
    defaults.update(kwargs)
    return Invoice.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- TripPayment --------------------------------------------------------------

def test_hod_can_create_and_confirm_trip_payment():
    tenant = make_tenant("t_tp_confirm")
    hod = make_user("tp_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        resp = call(TripPaymentViewSet, {"post": "create"}, hod, tenant, data={
            "trip": str(trip.id), "payment_type": "advance", "amount": "500000",
            "currency": "TZS", "payment_date": str(date.today()),
        })
        assert resp.status_code == 201, resp.data
        payment_id = resp.data["id"]

        confirm_resp = call(TripPaymentViewSet, {"post": "confirm"}, hod, tenant, pk=payment_id)
        assert confirm_resp.status_code == 200, confirm_resp.data
        assert confirm_resp.data["payment_status"] == "confirmed"
        assert confirm_resp.data["received_date"] is not None


def test_regular_staff_cannot_create_trip_payment():
    tenant = make_tenant("t_tp_denied")
    staff = make_user("tp_staff1", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        resp = call(TripPaymentViewSet, {"post": "create"}, staff, tenant, data={
            "trip": str(trip.id), "payment_type": "advance", "amount": "500000",
            "currency": "TZS", "payment_date": str(date.today()),
        })
        assert resp.status_code == 403


def test_cannot_confirm_already_confirmed_payment():
    tenant = make_tenant("t_tp_double_confirm")
    hod = make_user("tp_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        payment = TripPayment.objects.create(
            trip=trip, payment_type="final", amount=Decimal("100"), currency="TZS",
            payment_date=date.today(), payment_status="confirmed",
        )
        resp = call(TripPaymentViewSet, {"post": "confirm"}, hod, tenant, pk=payment.id)
        assert resp.status_code == 400


# -- TripAdditionalCharge + mirrored InvoiceLineItem --------------------------

def test_finance_can_add_charge_creates_mirrored_line_item():
    tenant = make_tenant("t_charge_create")
    finance_user = make_user("charge_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        invoice = make_invoice(trip=trip, currency="TZS")
        resp = call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "detention", "description": "Held at border",
            "amount": "150000",
        })
        assert resp.status_code == 201, resp.data

        invoice.refresh_from_db()
        assert invoice.subtotal == Decimal("150000")
        assert invoice.total_amount == Decimal("150000")
        li = InvoiceLineItem.objects.get(invoice=invoice)
        assert li.additional_charge_id is not None
        assert li.truck_assignment_id is None


def test_cannot_add_charge_without_an_invoice():
    tenant = make_tenant("t_charge_no_invoice")
    finance_user = make_user("charge_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        resp = call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "detention", "description": "Held at border", "amount": "150000",
        })
        assert resp.status_code == 400


def test_charge_currency_must_match_invoice_currency():
    tenant = make_tenant("t_charge_currency")
    finance_user = make_user("charge_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        make_invoice(trip=trip, currency="TZS")
        resp = call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "detention", "description": "Held at border",
            "amount": "150000", "currency": "USD",
        })
        assert resp.status_code == 400


def test_regular_staff_cannot_add_charge():
    tenant = make_tenant("t_charge_denied")
    staff = make_user("charge_staff1", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        make_invoice(trip=trip, currency="TZS")
        resp = call(TripAdditionalChargeViewSet, {"post": "create"}, staff, tenant, data={
            "trip": str(trip.id), "charge_type": "detention", "description": "Held at border", "amount": "150000",
        })
        assert resp.status_code == 403


def test_cancel_charge_removes_mirrored_line_item_and_recomputes_invoice():
    tenant = make_tenant("t_charge_cancel")
    finance_user = make_user("charge_fin4", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        invoice = make_invoice(trip=trip, currency="TZS")
        InvoiceLineItem.objects.create(invoice=invoice, description="Freight", quantity=1, unit_price=Decimal("1000000"))

        create_resp = call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "storage", "description": "Storage fee", "amount": "50000",
        })
        charge_id = create_resp.data["id"]
        invoice.refresh_from_db()
        assert invoice.subtotal == Decimal("1050000")

        cancel_resp = call(TripAdditionalChargeViewSet, {"post": "cancel"}, finance_user, tenant, pk=charge_id, data={"reason": "Waived"})
        assert cancel_resp.status_code == 200, cancel_resp.data
        invoice.refresh_from_db()
        assert invoice.subtotal == Decimal("1000000")


def test_cancel_charge_requires_reason():
    tenant = make_tenant("t_charge_cancel_reason")
    finance_user = make_user("charge_fin5", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        make_invoice(trip=trip, currency="TZS")
        create_resp = call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "storage", "description": "Storage fee", "amount": "50000",
        })
        resp = call(TripAdditionalChargeViewSet, {"post": "cancel"}, finance_user, tenant, pk=create_resp.data["id"])
        assert resp.status_code == 400


def test_charge_added_after_full_payment_demotes_invoice_from_paid():
    """The real bug fixed in Invoice.update_status_from_payments(): adding
    a charge after an invoice is fully PAID must demote it back to
    PARTIALLY_PAID, not silently leave it PAID with a positive
    outstanding_amount."""
    tenant = make_tenant("t_charge_demote_paid")
    finance_user = make_user("charge_fin6", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        invoice = make_invoice(trip=trip, currency="TZS")
        InvoiceLineItem.objects.create(invoice=invoice, description="Freight", quantity=1, unit_price=Decimal("100000"))
        invoice.refresh_from_db()
        invoice.record_payment(amount=Decimal("100000"))
        invoice.refresh_from_db()
        assert invoice.invoice_status == "paid"

        call(TripAdditionalChargeViewSet, {"post": "create"}, finance_user, tenant, data={
            "trip": str(trip.id), "charge_type": "demurrage", "description": "Late return", "amount": "20000",
        })
        invoice.refresh_from_db()
        assert invoice.invoice_status == "partially_paid"
        assert invoice.outstanding_amount == Decimal("20000")


# -- ContractTermTemplate / TripContractTerm -----------------------------------

def test_finance_can_create_contract_term_template():
    tenant = make_tenant("t_ctt_create")
    finance_user = make_user("ctt_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        resp = call(ContractTermTemplateViewSet, {"post": "create"}, finance_user, tenant, data={
            "name": "Standard Payment Terms", "contract_term": "Payment due within 30 days.",
        })
        assert resp.status_code == 201, resp.data


def test_regular_staff_cannot_create_contract_term_template():
    tenant = make_tenant("t_ctt_denied")
    staff = make_user("ctt_staff1", tenant)
    with schema_context(tenant.schema_name):
        resp = call(ContractTermTemplateViewSet, {"post": "create"}, staff, tenant, data={
            "name": "Standard Payment Terms", "contract_term": "Payment due within 30 days.",
        })
        assert resp.status_code == 403


def test_trip_contract_term_snapshots_template_text():
    tenant = make_tenant("t_tct_snapshot")
    staff = make_user("tct_staff1", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        template = ContractTermTemplate.objects.create(name="Standard", contract_term="Original text")
        resp = call(TripContractTermViewSet, {"post": "create"}, staff, tenant, data={
            "trip": str(trip.id), "template": str(template.id),
        })
        assert resp.status_code == 201, resp.data
        assert resp.data["contract_term"] == "Original text"
        assert resp.data["is_custom"] is False

        template.contract_term = "Changed text"
        template.save()
        term = TripContractTerm.objects.get(pk=resp.data["id"])
        assert term.contract_term == "Original text"


def test_trip_contract_term_requires_template_or_text():
    tenant = make_tenant("t_tct_missing")
    staff = make_user("tct_staff2", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        resp = call(TripContractTermViewSet, {"post": "create"}, staff, tenant, data={"trip": str(trip.id)})
        assert resp.status_code == 400


# -- Destination ----------------------------------------------------------------

def test_any_tenant_member_can_create_destination():
    tenant = make_tenant("t_dest_create")
    staff = make_user("dest_staff1", tenant)
    with schema_context(tenant.schema_name):
        resp = call(DestinationViewSet, {"post": "create"}, staff, tenant, data={
            "name": "Lusaka, Zambia", "country": "Zambia",
        })
        assert resp.status_code == 201, resp.data


def test_destination_name_unique():
    tenant = make_tenant("t_dest_unique")
    with schema_context(tenant.schema_name):
        Destination.objects.create(name="Lusaka, Zambia")
        with pytest.raises(Exception):
            Destination.objects.create(name="Lusaka, Zambia")


# -- TransportationExpense -------------------------------------------------------

def test_expense_syncs_from_cash_request():
    tenant = make_tenant("t_exp_sync")
    staff = make_user("exp_staff1", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        cash_request = CashRequest.objects.create(description="Fuel top-up", amount_requested=Decimal("80000"), currency="TZS", requested_by=staff)
        resp = call(TransportationExpenseViewSet, {"post": "create"}, staff, tenant, data={
            "trip": str(trip.id), "cash_request": str(cash_request.id), "category": "fuel",
        })
        assert resp.status_code == 201, resp.data
        assert Decimal(resp.data["amount_requested"]) == Decimal("80000")
        assert resp.data["operational_status"] == "pending"
        assert resp.data["requested_by_name"]

        cash_request.approval_status = "approved"
        cash_request.amount_approved = Decimal("75000")
        cash_request.save()

        resync_resp = call(TransportationExpenseViewSet, {"post": "resync"}, staff, tenant, pk=resp.data["id"])
        assert resync_resp.status_code == 200, resync_resp.data
        assert resync_resp.data["operational_status"] == "approved"
        assert Decimal(resync_resp.data["amount_approved"]) == Decimal("75000")


def test_expense_mark_paid():
    tenant = make_tenant("t_exp_paid")
    staff = make_user("exp_staff2", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        cash_request = CashRequest.objects.create(description="Toll fees", amount_requested=Decimal("20000"), currency="TZS", requested_by=staff)
        expense = TransportationExpense.objects.create(
            trip=trip, cash_request=cash_request, category="toll", amount_requested=Decimal("20000"),
        )
        expense.mark_paid()
        expense.refresh_from_db()
        assert expense.operational_status == "paid"


def test_transportation_cash_request_creates_trip_expense():
    tenant = make_tenant("t_exp_auto_create")
    staff = make_user("exp_auto_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        cash_request = CashRequest.objects.create(
            description="Toll fees on the highway",
            amount_requested=Decimal("25000"),
            currency="TZS",
            requested_by=staff,
            is_transportation_request=True,
            trip=trip,
        )
        expense = TransportationExpense.objects.get(cash_request=cash_request)
        assert expense.trip_id == trip.id
        assert expense.operational_status == "pending"
        assert Decimal(expense.amount_requested) == Decimal("25000")
        assert expense.category == "toll"
        assert expense.description == "Toll fees on the highway"

        cash_request.approve(staff, amount=Decimal("25000"))
        expense.refresh_from_db()
        assert expense.operational_status == "approved"
        assert Decimal(expense.amount_approved) == Decimal("25000")


def test_office_cash_request_does_not_create_trip_expense():
    tenant = make_tenant("t_exp_office_skip")
    staff = make_user("exp_office_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        cash_request = CashRequest.objects.create(
            description="Office supplies",
            amount_requested=Decimal("10000"),
            currency="TZS",
            requested_by=staff,
            is_office_request=True,
            trip=trip,
        )
        assert not TransportationExpense.objects.filter(cash_request=cash_request).exists()


def test_trip_expense_list_backfills_existing_cash_requests():
    tenant = make_tenant("t_exp_backfill")
    staff = make_user("exp_backfill_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip()
        cash_request = CashRequest.objects.create(
            description="Fuel top-up",
            amount_requested=Decimal("80000"),
            currency="TZS",
            requested_by=staff,
            is_transportation_request=True,
            trip=trip,
        )
        TransportationExpense.all_objects.filter(cash_request=cash_request).delete()
        assert not TransportationExpense.objects.filter(trip=trip).exists()

        from apps.transportation.services.expense_sync import ensure_expenses_for_trip
        ensure_expenses_for_trip(trip.id)
        expense = TransportationExpense.objects.get(cash_request=cash_request)
        assert expense.trip_id == trip.id
        assert expense.category == "fuel"


# -- Trip financial summary (FX conversion) ------------------------------------

def test_financial_summary_converts_paid_tzs_expense_to_usd_trip():
    tenant = make_tenant("t_fin_fx_convert")
    staff = make_user("fin_fx_staff", tenant)
    with schema_context(tenant.schema_name):
        from apps.transportation.services.trip_financial_summary import get_trip_financial_summary

        trip = make_trip(
            currency="USD",
            quotation_amount=Decimal("4000.00"),
            fx_rates={"USD": 1, "TZS": float(Decimal("1") / Decimal("2700"))},
        )
        cash_request = CashRequest.objects.create(
            description="Mileage",
            amount_requested=Decimal("500000"),
            amount_approved=Decimal("500000"),
            amount_paid=Decimal("500000"),
            currency="TZS",
            approval_status="approved",
            payment_status="paid",
            requested_by=staff,
            trip=trip,
            is_transportation_request=True,
        )
        expense = TransportationExpense.objects.get(cash_request=cash_request)
        expense.operational_status = "paid"
        expense.amount_approved = Decimal("500000")
        expense.save(update_fields=["operational_status", "amount_approved", "updated_at"])

        summary = get_trip_financial_summary(trip)
        assert Decimal(summary["actual_spend"]) == Decimal("185.19")
        assert Decimal(summary["variance"]) == Decimal("3814.81")
        assert summary["margin_percent"] < 100
        assert "TZS" in summary["expenses_by_currency"]
        assert summary["missing_fx_currencies"] == []


def test_financial_summary_missing_fx_excludes_foreign_spend():
    tenant = make_tenant("t_fin_fx_missing")
    staff = make_user("fin_fx_missing_staff", tenant)
    with schema_context(tenant.schema_name):
        from apps.transportation.services.trip_financial_summary import get_trip_financial_summary

        trip = make_trip(currency="USD", quotation_amount=Decimal("4000.00"), fx_rates={"USD": 1})
        cash_request = CashRequest.objects.create(
            description="Mileage",
            amount_requested=Decimal("500000"),
            amount_paid=Decimal("500000"),
            currency="TZS",
            approval_status="approved",
            payment_status="paid",
            requested_by=staff,
            trip=trip,
            is_transportation_request=True,
        )
        expense = TransportationExpense.objects.get(cash_request=cash_request)
        expense.operational_status = "paid"
        expense.save(update_fields=["operational_status", "updated_at"])

        summary = get_trip_financial_summary(trip)
        assert Decimal(summary["actual_spend"]) == Decimal("0.00")
        assert "TZS" in summary["missing_fx_currencies"]
        assert Decimal(summary["expenses_by_currency"]["TZS"]["paid"]) == Decimal("500000.00")


def test_financial_summary_converts_issued_fuel_in_foreign_currency():
    tenant = make_tenant("t_fin_fx_fuel")
    staff = make_user("fin_fx_fuel_staff", tenant)
    with schema_context(tenant.schema_name):
        from apps.fuel.models import FuelOrder, FuelProvider
        from apps.transportation.services.trip_financial_summary import get_trip_financial_summary

        trip = make_trip(
            currency="USD",
            quotation_amount=Decimal("4000.00"),
            fx_rates={"USD": 1, "TZS": float(Decimal("1") / Decimal("2700"))},
        )
        provider = FuelProvider.objects.create(name="Lake Oil")
        FuelOrder.objects.create(
            trip=trip,
            provider=provider,
            requested_by=staff,
            order_status="issued",
            currency="TZS",
            liters_requested=Decimal("1000"),
            liters_issued=Decimal("1000"),
            unit_price=Decimal("2700"),
        )

        summary = get_trip_financial_summary(trip)
        assert Decimal(summary["fuel_cost"]) == Decimal("1000.00")
        assert Decimal(summary["actual_spend"]) == Decimal("1000.00")


# -- cross-tenant isolation ---------------------------------------------------

def test_trip_additional_charges_isolated_across_tenants():
    tenant_a = make_tenant("t_charge_iso_a")
    tenant_b = make_tenant("t_charge_iso_b")
    with schema_context(tenant_a.schema_name):
        trip = make_trip()
        TripAdditionalCharge.objects.create(
            trip=trip, charge_type="other", description="Test", amount=Decimal("1000"), currency="TZS",
        )
        assert TripAdditionalCharge.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert TripAdditionalCharge.objects.count() == 0

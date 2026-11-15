"""A payment recorded straight on an invoice remembers who took it in and
can be cancelled; a receipt split is cancelled with its receipt."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.finance.models import Invoice, Payment
from apps.finance.serializers import InvoiceDetailSerializer, PaymentSerializer
from apps.finance.views.payments import PaymentViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db
D = Decimal


def make_user(tenant, archetype="finance"):
    name = f"u{uuid.uuid4().hex[:8]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x",
                                    first_name="Sophia", last_name="Mkwanda")
    Membership.objects.create(user=user, tenant=tenant, role="staff", archetype=archetype, status="active")
    return user


def cancel(user, tenant, payment, reason="Bounced"):
    req = APIRequestFactory().post("/", {"reason": reason}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return PaymentViewSet.as_view({"post": "cancel"})(req, pk=str(payment.pk))


def test_direct_payment_records_who_and_can_be_cancelled():
    name = f"t_paycancel_{uuid.uuid4().hex[:8]}"
    tenant = Tenant.objects.create(schema_name=name, name=name)
    finance, staff = make_user(tenant), make_user(tenant, archetype="none")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        invoice = Invoice.objects.create(client=client, invoice_date=date.today(), currency="USD",
                                         invoice_status="sent", total_amount=D("20000"))
        payment = invoice.record_payment(amount=D("10000"), method="bank", user=finance)
        assert PaymentSerializer(payment).data["recorded_by"] == "Sophia Mkwanda"
        invoice.refresh_from_db()
        assert invoice.paid_amount == D("10000")

        assert cancel(staff, tenant, payment).status_code == 403
        assert cancel(finance, tenant, payment, reason="").status_code == 400
        resp = cancel(finance, tenant, payment)
        assert resp.status_code == 200, resp.data
        invoice.refresh_from_db()
        assert invoice.paid_amount == D("0") and invoice.outstanding_amount == D("20000")
        assert cancel(finance, tenant, payment).status_code == 404  # only once

        listed = InvoiceDetailSerializer(invoice).data["payments"]
        assert [(p["cancelled"], p["cancel_reason"]) for p in listed] == [(True, "Bounced")]
        assert Payment.all_objects.get(pk=payment.pk).status == "deleted"

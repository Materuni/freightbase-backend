"""A payment is recorded once (Thosmamis test_payment_duplicates parity):
a stale copy of a record cannot pay it again, the same attempt (idempotency
key) sent twice records one payment, charges can't be negative, and a branch
deposit can't be approved twice."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.branches.models import Branch, BranchTransaction
from apps.cash.models import CashRequest
from apps.cash.tests.test_payment import make_approved_request, make_finance_user, make_tenant

pytestmark = pytest.mark.django_db
D = Decimal


def _payments(cr):
    return BranchTransaction.objects.filter(source_object_id=str(cr.id), is_reversal=False)


def test_stale_copy_cannot_pay_twice():
    tenant = make_tenant("t_pay_stale")
    with schema_context(tenant.schema_name):
        cashier = make_finance_user("dup_cashier", tenant)
        branch = Branch.objects.create(name="Dar", branch_code="DAR", balance_usd=D("1000"))
        cr = make_approved_request(amount=D("300"), requested_by=cashier)
        stale = CashRequest.objects.get(pk=cr.pk)          # loaded before the first payment
        cr.process_payment(processed_by=cashier, branch=branch, payment_method="cash")
        with pytest.raises(ValueError):
            stale.process_payment(processed_by=cashier, branch=branch, payment_method="cash")
        branch.refresh_from_db()
        assert branch.balance_usd == D("700")               # debited once
        assert _payments(cr).count() == 1


def test_same_attempt_twice_records_one_payment():
    tenant = make_tenant("t_pay_idem")
    with schema_context(tenant.schema_name):
        cashier = make_finance_user("idem_cashier", tenant)
        branch = Branch.objects.create(name="Arusha", branch_code="ARU", balance_usd=D("1000"))
        cr = make_approved_request(amount=D("500"), requested_by=cashier)
        cr.process_payment(processed_by=cashier, branch=branch, payment_method="cash", amount=D("100"), idempotency_key="k-1")
        again = CashRequest.objects.get(pk=cr.pk)
        again.process_payment(processed_by=cashier, branch=branch, payment_method="cash", amount=D("100"), idempotency_key="k-1")
        assert again._idempotent_replay is True
        branch.refresh_from_db()
        assert branch.balance_usd == D("900")
        assert _payments(cr).count() == 1 and _payments(cr).first().idempotency_key == "k-1"
        # A new attempt (new key) is a real second partial payment.
        again.process_payment(processed_by=cashier, branch=branch, payment_method="cash", amount=D("100"), idempotency_key="k-2")
        assert _payments(cr).count() == 2


def test_key_cannot_be_reused_for_another_request():
    tenant = make_tenant("t_pay_idem_other")
    with schema_context(tenant.schema_name):
        cashier = make_finance_user("idem_other", tenant)
        branch = Branch.objects.create(name="Moshi", branch_code="MOS", balance_usd=D("1000"))
        a = make_approved_request(amount=D("100"), requested_by=cashier)
        b = make_approved_request(amount=D("100"), requested_by=cashier)
        a.process_payment(processed_by=cashier, branch=branch, payment_method="cash", idempotency_key="shared")
        with pytest.raises(ValueError):
            b.process_payment(processed_by=cashier, branch=branch, payment_method="cash", idempotency_key="shared")


def test_negative_charges_refused():
    tenant = make_tenant("t_pay_neg")
    with schema_context(tenant.schema_name):
        cashier = make_finance_user("neg_cashier", tenant)
        branch = Branch.objects.create(name="Tanga", branch_code="TAN", balance_usd=D("1000"))
        cr = make_approved_request(amount=D("100"), requested_by=cashier)
        with pytest.raises(ValueError):
            cr.process_payment(processed_by=cashier, branch=branch, payment_method="mobile", transaction_charges=D("-50"))
        branch.refresh_from_db()
        assert branch.balance_usd == D("1000")

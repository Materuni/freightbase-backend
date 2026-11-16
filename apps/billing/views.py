from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.permissions import IsTenantMember
from apps.accounts.schema import TAG_AUTH_TENANT, DetailResponse, ChangePlanRequest
from apps.billing.models import Plan, Subscription
from apps.billing.serializers import PlanSerializer, SubscriptionSerializer
from apps.billing.services import change_plan


class PublicPlansView(APIView):
    """Dynamic, admin-editable pricing — served on the apex so the register
    page and marketing site always reflect whatever's configured in the Plan
    Configuration Console, never a hardcoded list in frontend code."""
    permission_classes = [AllowAny]

    @extend_schema(summary="List public pricing plans", responses={200: PlanSerializer(many=True)})
    def get(self, request):
        plans = Plan.objects.all()  # StatusModel default manager = active only
        return Response(PlanSerializer(plans, many=True).data)


class MySubscriptionView(APIView):
    """The current tenant's subscription — powers the in-app Billing page."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Current workspace subscription",
        responses={200: SubscriptionSerializer, 404: DetailResponse},
    )
    def get(self, request):
        subscription = getattr(request.tenant, "subscription", None)
        if subscription is None:
            return Response({"detail": "No subscription on this workspace."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SubscriptionSerializer(subscription).data)


class ChangePlanView(APIView):
    """Self-service plan change (owner/admin only). Changes the plan tier —
    and therefore the feature/seat limits — immediately. Does NOT process a
    payment: real payment-gateway integration (mobile money / card) is a
    separate follow-up; until then this is a trust-based upgrade path, same
    as inviting sales to adjust an account manually."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Change the workspace plan",
        request=ChangePlanRequest,
        responses={200: SubscriptionSerializer, 400: DetailResponse, 403: DetailResponse, 404: DetailResponse},
    )
    def post(self, request):
        from apps.accounts.models import Membership
        is_admin = Membership.objects.filter(
            user=request.user, tenant=request.tenant, role__in=["owner", "admin"], status="active"
        ).exists()
        if not is_admin:
            return Response({"detail": "Only owners/admins can change the plan."}, status=status.HTTP_403_FORBIDDEN)

        plan_code = request.data.get("plan_code")
        plan = Plan.objects.filter(code=plan_code).first()
        if plan is None:
            return Response({"detail": "Unknown plan."}, status=status.HTTP_400_BAD_REQUEST)

        subscription = getattr(request.tenant, "subscription", None)
        if subscription is None:
            return Response({"detail": "No subscription on this workspace."}, status=status.HTTP_404_NOT_FOUND)
        if subscription.status != "trialing":
            # Outside the trial a plan change is part of a payment (see
            # apps.billing.services.payments): it happens when the money does.
            return Response({"detail": "To change plan, pay for the new plan below."},
                            status=status.HTTP_400_BAD_REQUEST)

        change_plan(subscription, plan)
        return Response(SubscriptionSerializer(subscription).data)


# ── online payments ───────────────────────────────────────────────────

def _is_billing_admin(request):
    from apps.accounts.models import Membership
    return Membership.objects.filter(
        user=request.user, tenant=request.tenant, role__in=["owner", "admin"], status="active"
    ).exists()


def _checkout_row(c):
    return {
        "id": str(c.id), "plan": {"code": c.plan.code, "name": c.plan.name}, "months": c.months,
        "amount": str(c.amount), "currency": c.currency, "status": c.status, "redirect_url": c.redirect_url,
        "instructions": c.instructions, "failure_reason": c.failure_reason, "provider": c.provider,
        "provider_reference": c.provider_reference, "phone": c.phone, "created_at": c.created_at, "paid_at": c.paid_at,
        "paid_until": c.payment.period_end if c.payment_id else None,
        "period_start": c.payment.period_start if c.payment_id else None,
        "receipt": (c.payment.reference or c.provider_reference) if c.payment_id else "",
        "expires_at": c.expires_at, "network": (c.provider_data or {}).get("network", ""),
    }


class CheckoutsView(APIView):
    """POST: start paying online (owner/admin). GET: this workspace's attempts."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(tags=[TAG_AUTH_TENANT], summary="Online payment attempts", request=None, responses={200: dict})
    def get(self, request):
        from apps.billing.models import Checkout
        rows = Checkout.objects.select_related("plan", "payment").filter(tenant=request.tenant)[:30]
        return Response([_checkout_row(c) for c in rows])

    @extend_schema(tags=[TAG_AUTH_TENANT], summary="Start an online payment", request=None, responses={201: dict})
    def post(self, request):
        from apps.billing.services.payments import start_checkout
        if not _is_billing_admin(request):
            return Response({"detail": "Only owners/admins can pay for the workspace."}, status=status.HTTP_403_FORBIDDEN)
        d = request.data
        try:
            checkout = start_checkout(request.user, request.tenant, d.get("plan_code") or "", d.get("months"),
                                      d.get("phone") or "", d.get("network") or "")
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_checkout_row(checkout), status=status.HTTP_201_CREATED)


class CheckoutQuoteView(APIView):
    """What a payment would cover, before paying (checkout page summary)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(tags=[TAG_AUTH_TENANT], summary="Quote an online payment", responses={200: dict})
    def get(self, request):
        from apps.billing.services.payments import quote
        try:
            data = quote(request.tenant, request.query_params.get("plan") or "", request.query_params.get("months") or 1)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(data)


class CheckoutDetailView(APIView):
    """The payer comes back from the provider: where does it stand? Asks the
    provider (at most every 15 s) while still pending."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(tags=[TAG_AUTH_TENANT], summary="Online payment status", responses={200: dict})
    def get(self, request, pk):
        from datetime import timedelta
        from django.shortcuts import get_object_or_404
        from django.utils import timezone
        from apps.billing.models import Checkout
        from apps.billing.services.payments import check_checkout
        checkout = get_object_or_404(Checkout.objects.select_related("plan", "payment"), pk=pk, tenant=request.tenant)
        if checkout.status == "pending" and (
                checkout.last_checked_at is None or checkout.last_checked_at < timezone.now() - timedelta(seconds=15)):
            checkout = check_checkout(checkout)
        return Response(_checkout_row(checkout))


class PaymentHistoryView(APIView):
    """Money this workspace has paid (manual and online)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(tags=[TAG_AUTH_TENANT], summary="Subscription payments", responses={200: dict})
    def get(self, request):
        from apps.console.models import PlatformPayment
        from apps.integrations.payments import provider_label
        rows = PlatformPayment.objects.filter(tenant=request.tenant, status="confirmed")[:50]
        return Response([{
            "id": str(p.id), "paid_on": p.paid_on, "amount": str(p.amount), "currency": p.currency,
            "method": p.get_method_display(), "reference": p.reference, "months": p.months,
            "period_start": p.period_start, "period_end": p.period_end, "via": provider_label(p.provider),
        } for p in rows])


class PaymentWebhookView(APIView):
    """Providers call this (public, on the API apex). Every call is stored
    before anything else; credit only follows a status check."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Payment provider webhook", request=None, responses={200: dict})
    def post(self, request, provider):
        from apps.billing.services.payments import handle_webhook
        code, outcome = handle_webhook(provider, request.body, dict(request.headers))
        return Response({"outcome": outcome}, status=code)


class SandboxCompleteView(APIView):
    """Development only: the sandbox checkout page's Pay / Fail buttons."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(summary="Sandbox: finish a test payment", request=None, responses={200: dict})
    def post(self, request):
        from apps.billing.services.payments import sandbox_complete
        code, outcome = sandbox_complete(str(request.data.get("reference") or ""), str(request.data.get("outcome") or ""))
        return Response({"outcome": outcome}, status=code)

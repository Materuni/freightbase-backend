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

        change_plan(subscription, plan)
        return Response(SubscriptionSerializer(subscription).data)

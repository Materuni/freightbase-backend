from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsOwnerOrHOD, IsTenantMember
from apps.finance.models import LeaveRequest
from apps.finance.permissions import is_hod, is_management
from apps.finance.serializers import LeaveRequestSerializer
from apps.branches.exceptions import InsufficientBalance


class LeaveRequestViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Matches Thosmamis's `LeaveRequest*View` family
    (`apps/accounts/views/leave_request_views.py`), consolidated into one
    ViewSet + actions per this program's established convention. Base
    list/retrieve is role-scoped: Owner/Admin/HOD see every request,
    everyone else sees only their own -- matches Thosmamis's
    `user.is_superuser or user.is_md() or user.is_hod()` check exactly."""

    serializer_class = LeaveRequestSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["approval_status", "payment_status", "employee"]

    def get_queryset(self):
        """Owner-only scoping applies to the plain `list`/`retrieve`
        actions (self-service browsing) -- `approve`/`reject`/`pay`/
        `pending_approvals`/`approved_unpaid` all have their own explicit
        permission gate already (`get_permissions()` below) and must
        operate on the full queryset, or a Finance user who isn't the
        record's own employee would 404 on `get_object()` before their
        permission class is ever consulted."""
        qs = LeaveRequest.internal.select_related("employee", "approved_by", "paid_by", "branch")
        if self.action not in ("list", "retrieve"):
            return qs
        if is_management(self.request) or is_hod(self.request):
            return qs
        return qs.filter(employee=self.request.user)

    def get_permissions(self):
        if self.action in ("approve", "reject", "pending_approvals"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        if self.action in ("pay", "approved_unpaid", "cancel_payment"):
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    def perform_update(self, serializer):
        if serializer.instance.employee_id != self.request.user.id or serializer.instance.approval_status != "pending":
            self.permission_denied(self.request, message="Only the owner can edit their own pending leave request.")
        serializer.save()

    def perform_destroy(self, instance):
        if instance.employee_id != self.request.user.id or instance.approval_status != "pending":
            self.permission_denied(self.request, message="Only the owner can delete their own pending leave request.")
        instance.soft_delete()

    @action(detail=False, methods=["get"])
    def mine(self, request):
        """Matches Thosmamis's `MyLeaveRequestsView`."""
        requests = LeaveRequest.internal.filter(employee=request.user).select_related("approved_by", "paid_by", "branch")
        return Response(self.get_serializer(requests, many=True).data)

    @action(detail=False, methods=["get"], url_path="pending-approvals")
    def pending_approvals(self, request):
        requests = LeaveRequest.internal.filter(approval_status="pending").select_related("employee")
        return Response(self.get_serializer(requests, many=True).data)

    @action(detail=False, methods=["get"], url_path="approved-unpaid")
    def approved_unpaid(self, request):
        requests = LeaveRequest.internal.filter(approval_status="approved", payment_status="not_paid").select_related("employee")
        return Response(self.get_serializer(requests, many=True).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        leave_request = self.get_object()
        try:
            leave_request.approve(approved_by=request.user, notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(leave_request).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        leave_request = self.get_object()
        try:
            leave_request.reject(rejected_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(leave_request).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.branches.models import Branch

        leave_request = self.get_object()
        branch = None
        if leave_request.amount and leave_request.amount > 0:
            branch = Branch.internal.filter(pk=request.data.get("branch")).first()
            if not branch:
                return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            leave_request.process_payment(
                processed_by=request.user, branch=branch,
                payment_method=request.data.get("payment_method", "cash"),
                notes=request.data.get("notes", ""),
                idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(leave_request).data)

    @action(detail=True, methods=["post"], url_path="cancel-payment")
    def cancel_payment(self, request, pk=None):
        """Reverse this payout (a reason is required); the branch gets cash/mobile money back."""
        obj = self.get_object()
        try:
            obj.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(obj).data)

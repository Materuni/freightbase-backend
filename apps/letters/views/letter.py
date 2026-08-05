from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.letters.models import Letter
from apps.letters.serializers import LetterSerializer


def _is_admin(request):
    from apps.accounts.models import Membership
    return Membership.objects.filter(
        user=request.user, tenant=request.tenant, role__in=["owner", "admin"], status="active"
    ).exists()


class LetterViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = LetterSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["approval_status", "category", "sent_to", "language"]
    search_fields = ["reference_number", "subject", "content"]

    def get_queryset(self):
        return Letter.internal.select_related("sent_to", "category", "created_by")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can approve letters."}, status=403)
        letter = self.get_object()
        try:
            letter.approve(request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(LetterSerializer(letter).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can reject letters."}, status=403)
        letter = self.get_object()
        try:
            letter.reject(request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(LetterSerializer(letter).data)

    @action(detail=True, methods=["post"])
    def sign(self, request, pk=None):
        letter = self.get_object()
        try:
            letter.sign(request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(LetterSerializer(letter).data)

    @action(detail=True, methods=["post"])
    def mark_sent(self, request, pk=None):
        letter = self.get_object()
        try:
            letter.mark_sent()
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(LetterSerializer(letter).data)

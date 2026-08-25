from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsTenantMember
from apps.notifications.models import NotificationMessage
from apps.notifications.serializers import NotificationSerializer


class NotificationListView(APIView):
    """Own notifications for this workspace, newest first, plus an unread
    count — the AppShell bell polls this."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        qs = NotificationMessage.objects.filter(recipient=request.user)[:50]
        return Response({
            "results": NotificationSerializer(qs, many=True).data,
            "unread_count": NotificationMessage.objects.filter(recipient=request.user, read_at__isnull=True).count(),
        })


class MarkNotificationReadView(APIView):
    permission_classes = [IsAuthenticated, IsTenantMember]

    def post(self, request, pk):
        n = NotificationMessage.objects.filter(pk=pk, recipient=request.user).first()
        if not n:
            return Response(status=404)
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response(NotificationSerializer(n).data)


class MarkAllNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated, IsTenantMember]

    def post(self, request):
        NotificationMessage.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return Response({"detail": "All notifications marked read."})

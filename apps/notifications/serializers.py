from rest_framework import serializers
from apps.notifications.models import NotificationMessage


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationMessage
        fields = ["id", "title", "body", "level", "link", "read_at", "created_at"]
        read_only_fields = fields

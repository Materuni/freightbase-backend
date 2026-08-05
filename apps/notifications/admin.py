from django.contrib import admin
from apps.notifications.models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "level", "read_at", "created_at")
    list_filter = ("level",)
    search_fields = ("title", "body")

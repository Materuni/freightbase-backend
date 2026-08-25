from django.contrib import admin
from apps.notifications.models import NotificationDelivery, NotificationMessage


@admin.register(NotificationMessage)
class NotificationMessageAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "level", "read_at", "created_at")
    list_filter = ("level",)
    search_fields = ("title", "body")


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    list_display = ("message", "channel", "status", "sent_at", "created_at")
    list_filter = ("channel", "status")

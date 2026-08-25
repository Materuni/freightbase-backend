"""Single entry point other apps call to raise a notification."""
from django.utils import timezone

from apps.notifications.models import NotificationDelivery, NotificationMessage


def notify(
    user,
    title: str,
    body: str = "",
    *,
    level: str = "info",
    link: str = "",
    notification_type: str = "general",
    channels: list[str] | None = None,
) -> NotificationMessage:
    message = NotificationMessage.objects.create(
        recipient=user,
        notification_type=notification_type,
        title=title,
        body=body,
        level=level,
        link=link,
    )

    NotificationDelivery.objects.create(
        message=message, channel="in_app", status="sent", sent_at=timezone.now(),
    )

    selected = channels or []
    tenant_schema = _current_tenant_schema()
    for channel in selected:
        if channel not in ("email", "sms"):
            continue
        delivery = NotificationDelivery.objects.create(message=message, channel=channel, status="queued")
        if tenant_schema:
            from apps.notifications.tasks.deliver import dispatch_channel_delivery
            dispatch_channel_delivery.delay(str(delivery.id), tenant_schema)

    return message


def _current_tenant_schema() -> str:
    from django.db import connection
    from django_tenants.utils import get_public_schema_name

    schema = connection.schema_name
    if schema == get_public_schema_name():
        return ""
    return schema

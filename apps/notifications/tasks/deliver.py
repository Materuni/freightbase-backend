from celery import shared_task
from django.utils import timezone
from django_tenants.utils import schema_context


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def dispatch_channel_delivery(self, delivery_id: str, tenant_schema: str):
    from apps.notifications.models import NotificationDelivery

    with schema_context(tenant_schema):
        delivery = NotificationDelivery.objects.select_related("message", "message__recipient").filter(pk=delivery_id).first()
        if delivery is None or delivery.status != "queued":
            return

        user = delivery.message.recipient
        try:
            if delivery.channel == "email" and user.email:
                from apps.integrations.email import send_email
                send_email(user.email, delivery.message.title, delivery.message.body, delivery.message.body)
            elif delivery.channel == "sms" and user.phone:
                from apps.integrations.sms import send_sms
                send_sms(user.phone, f"{delivery.message.title}: {delivery.message.body}".strip())
            else:
                delivery.status = "skipped"
                delivery.save(update_fields=["status", "updated_at"])
                return

            delivery.status = "sent"
            delivery.sent_at = timezone.now()
            delivery.save(update_fields=["status", "sent_at", "updated_at"])
        except Exception as exc:
            delivery.status = "failed"
            delivery.error_message = str(exc)[:500]
            delivery.save(update_fields=["status", "error_message", "updated_at"])
            raise self.retry(exc=exc)

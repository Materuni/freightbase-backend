"""Single entry point other apps call to raise a notification — never
construct Notification objects directly elsewhere, so delivery channels
(email/SMS/push) have one place to grow into later."""
from apps.notifications.models import Notification


def notify(user, title: str, body: str = "", *, level: str = "info", link: str = "") -> Notification:
    return Notification.objects.create(recipient=user, title=title, body=body, level=level, link=link)

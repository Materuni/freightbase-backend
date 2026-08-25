from django.conf import settings

from .base import EmailAdapter


class DjangoSMTPAdapter(EmailAdapter):
    name = "django_smtp"

    def send(self, to: str, subject: str, html: str, text: str = "", attachments=None) -> str:
        from django.core.mail import EmailMultiAlternatives

        msg = EmailMultiAlternatives(subject=subject, body=text or html, to=[to])
        if html:
            msg.attach_alternative(html, "text/html")
        msg.send()
        return "email-sent"


_ADAPTERS = {"django_smtp": DjangoSMTPAdapter}


def send_email(to: str, subject: str, html: str, text: str = "", attachments=None) -> str:
    if not settings.EMAIL_HOST:
        return "email-noop"
    adapter_cls = _ADAPTERS[settings.EMAIL_PROVIDER]
    return adapter_cls().send(to, subject, html, text, attachments)

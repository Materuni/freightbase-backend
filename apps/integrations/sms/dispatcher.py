from django.conf import settings

from .nextsms import NextSMSAdapter

_ADAPTERS = {"nextsms": NextSMSAdapter}


def send_sms(phone: str, message: str) -> str:
    """Public entry point for SMS delivery. No-ops when credentials are unset."""
    if not settings.SMS_USERNAME or not settings.SMS_PASSWORD:
        return "sms-noop"
    adapter_cls = _ADAPTERS[settings.SMS_PROVIDER]
    return adapter_cls().send(phone, message)

import base64

import requests as http
from django.conf import settings

from .base import SMSAdapter


class PhoneNumberError(ValueError):
    pass


def clean_phone_number(phone: str) -> str:
    phone = str(phone).strip()
    if not phone.startswith("+255"):
        raise PhoneNumberError(f"Expected a +255 Tanzanian number, got: {phone!r}")
    return phone.replace("+", "")


class NextSMSAdapter(SMSAdapter):
    name = "nextsms"

    def send(self, phone: str, message: str) -> str:
        clean_number = clean_phone_number(phone)
        credentials = f"{settings.SMS_USERNAME}:{settings.SMS_PASSWORD}"
        auth_header = base64.b64encode(credentials.encode()).decode()
        response = http.post(
            f"{settings.SMS_BASE_URL}/api/sms/v1/text/single",
            json={"from": settings.SMS_SENDER_NAME, "to": clean_number, "text": message},
            headers={"Authorization": f"Basic {auth_header}", "Content-Type": "application/json"},
            timeout=10,
        )
        response.raise_for_status()
        return response.text

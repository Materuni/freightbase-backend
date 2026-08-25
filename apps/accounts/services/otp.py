import logging
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.accounts.models import OTPCode
from apps.accounts.services.phone import VERIFIED_PHONE_TAKEN, phone_already_verified
from apps.core.utils.crypto import hash_token
from apps.core.utils.phone import normalize_tz_phone
from apps.integrations.sms import send_sms

logger = logging.getLogger(__name__)


def _generate_code(length: int) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(length))


def _otp_message(code: str) -> str:
    expiry_minutes = max(1, settings.OTP_EXPIRY_SECONDS // 60)
    message = settings.OTP_SMS_TEMPLATE.format(
        code=code,
        brand=settings.SMS_BRAND_NAME,
        expiry_minutes=expiry_minutes,
    )
    message = re.sub(r"\s+", " ", message).strip()
    if len(message) > 160:
        logger.warning(
            "OTP SMS exceeds 160 chars (%s); may split into multiple segments.",
            len(message),
        )
    return message


def send_registration_otp(phone: str, *, exclude_user=None) -> None:
    phone = normalize_tz_phone(phone)
    if phone_already_verified(phone, exclude_user=exclude_user):
        raise ValueError(VERIFIED_PHONE_TAKEN)

    window_start = timezone.now() - timedelta(seconds=settings.OTP_REQUEST_RATE_WINDOW_SECONDS)
    recent_count = OTPCode.objects.filter(phone=phone, created_at__gte=window_start).count()
    if recent_count >= settings.OTP_REQUEST_RATE_LIMIT:
        raise ValueError("Too many requests. Try again later.")

    OTPCode.objects.filter(phone=phone, consumed_at__isnull=True, expires_at__gt=timezone.now()).update(
        consumed_at=timezone.now()
    )

    code = _generate_code(settings.OTP_CODE_LENGTH)
    OTPCode.objects.create(
        phone=phone,
        code_hash=hash_token(code),
        expires_at=timezone.now() + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
    )
    send_sms(phone, _otp_message(code))


def verify_registration_otp(phone: str, code: str, *, exclude_user=None) -> None:
    phone = normalize_tz_phone(phone)
    if phone_already_verified(phone, exclude_user=exclude_user):
        raise ValueError(VERIFIED_PHONE_TAKEN)

    otp = (
        OTPCode.objects.filter(phone=phone, consumed_at__isnull=True, expires_at__gt=timezone.now())
        .order_by("-created_at")
        .first()
    )
    if otp is None:
        raise ValueError("No pending verification for this phone number.")
    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        raise ValueError("Too many incorrect attempts. Request a new code.")
    if hash_token(code) != otp.code_hash:
        otp.attempts += 1
        otp.save(update_fields=["attempts"])
        raise ValueError("Incorrect verification code.")

    otp.consumed_at = timezone.now()
    otp.save(update_fields=["consumed_at"])

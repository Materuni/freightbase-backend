from django.test import override_settings

from apps.accounts.services.otp import _otp_message


def test_default_otp_message_within_single_sms_segment():
    message = _otp_message("123456")
    assert len(message) <= 160
    assert "123456" in message
    assert "Shehena" in message


def test_otp_message_uses_brand_from_settings():
    with override_settings(SMS_BRAND_NAME="Acme"):
        message = _otp_message("123456")
    assert "Acme" in message
    assert "Shehena" not in message

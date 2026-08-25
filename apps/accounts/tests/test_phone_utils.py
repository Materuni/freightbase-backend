import pytest

from apps.core.utils.phone import normalize_tz_phone


def test_normalize_tz_phone_accepts_e164():
    assert normalize_tz_phone("+255712345678") == "+255712345678"


def test_normalize_tz_phone_accepts_local_format():
    assert normalize_tz_phone("0712345678") == "+255712345678"


def test_normalize_tz_phone_strips_spaces():
    assert normalize_tz_phone("+255 712 345 678") == "+255712345678"


def test_normalize_tz_phone_strips_leading_zero_after_country_code():
    assert normalize_tz_phone("+2550712345678") == "+255712345678"


def test_normalize_tz_phone_rejects_invalid():
    with pytest.raises(ValueError):
        normalize_tz_phone("+254712345678")

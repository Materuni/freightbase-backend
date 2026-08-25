import re

_TZ_MOBILE = re.compile(r"^\+255\d{9}$")


def normalize_tz_phone(raw: str) -> str:
    """Normalize Tanzanian mobile numbers to E.164 (+255XXXXXXXXX)."""
    phone = re.sub(r"\s+", "", raw.strip())
    if phone.startswith("0") and len(phone) == 10:
        phone = f"+255{phone[1:]}"
    elif phone.startswith("255") and not phone.startswith("+"):
        phone = f"+{phone}"
    elif phone.startswith("+2550") and len(phone) == 14:
        # Common mistake: +2550712345678 instead of +255712345678
        phone = f"+255{phone[5:]}"
    if not _TZ_MOBILE.match(phone):
        raise ValueError("Enter a valid Tanzanian mobile number starting with +255.")
    return phone

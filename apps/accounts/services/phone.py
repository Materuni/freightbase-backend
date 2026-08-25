from apps.accounts.models import User

VERIFIED_PHONE_TAKEN = "This phone number is already linked to another account."


def phone_already_verified(phone: str, *, exclude_user=None) -> bool:
    qs = User.objects.filter(phone=phone, phone_verified_at__isnull=False)
    if exclude_user is not None:
        qs = qs.exclude(pk=exclude_user.pk)
    return qs.exists()

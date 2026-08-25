from rest_framework import serializers

from apps.accounts.services.phone import VERIFIED_PHONE_TAKEN, phone_already_verified
from apps.core.utils.phone import normalize_tz_phone
from apps.tenants import subdomains
from apps.tenants.models import Tenant

_COMPANY_SIZE_VALUES = [value for value, _ in Tenant.COMPANY_SIZE_CHOICES if value]


class _OTPPhoneSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)

    def validate_phone(self, value):
        try:
            phone = normalize_tz_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        exclude_user = self.context.get("user")
        if phone_already_verified(phone, exclude_user=exclude_user):
            raise serializers.ValidationError(VERIFIED_PHONE_TAKEN)
        return phone


class OTPRequestSerializer(_OTPPhoneSerializer):
    pass


class OTPVerifySerializer(_OTPPhoneSerializer):
    code = serializers.CharField(max_length=10)


class OnboardingWorkspaceSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    company_size = serializers.ChoiceField(choices=_COMPANY_SIZE_VALUES, required=False, allow_blank=True)
    subdomain = serializers.CharField(max_length=40, required=False, allow_blank=True)

    def validate_subdomain(self, value):
        if not value:
            return ""
        sub = subdomains.normalize(value)
        tenant = self.context.get("tenant")
        current = tenant.domains.filter(is_primary=True).first() if tenant else None
        current_sub = current.domain.split(".")[0] if current else ""
        if sub == current_sub:
            return sub
        available, reason = subdomains.check(sub)
        if not available:
            raise serializers.ValidationError(reason)
        return sub

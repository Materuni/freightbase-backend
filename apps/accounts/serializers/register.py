from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.services.registration import generate_subdomain_label, register_tenant
from apps.accounts.tokens import issue_onboarding_token, split_full_name


class TenantRegistrationSerializer(serializers.Serializer):
    """Fast self-serve signup: creates tenant row + owner, dispatches async schema."""

    admin_full_name = serializers.CharField(max_length=301)
    admin_email = serializers.EmailField()
    admin_password = serializers.CharField(min_length=8, write_only=True)

    def validate_admin_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def create(self, validated_data):
        first_name, last_name = split_full_name(validated_data["admin_full_name"])
        default_name = f"{first_name}'s Workspace" if first_name else "My Workspace"
        subdomain_label = generate_subdomain_label(first_name or validated_data["admin_email"].split("@")[0])
        schema_name = subdomain_label.replace("-", "_")

        try:
            tenant, user = register_tenant(
                company_name=default_name,
                subdomain_label=subdomain_label,
                schema_name=schema_name,
                admin_email=validated_data["admin_email"],
                admin_first_name=first_name,
                admin_last_name=last_name,
                admin_password=validated_data["admin_password"],
            )
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

        return {
            "onboarding_token": issue_onboarding_token(user, tenant),
            "onboarding_step": "phone_verification",
            "workspace_status": tenant.schema_status,
            "subdomain": subdomain_label,
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "schema": tenant.schema_name,
            },
        }

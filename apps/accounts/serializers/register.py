from django.conf import settings
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, Membership
from apps.accounts.utils import username_from_email
from apps.tenants.models import Tenant, Domain
from apps.tenants import subdomains
from apps.billing.models import Plan
from apps.billing.services import start_trial


class TenantRegistrationSerializer(serializers.Serializer):
    """Self-service sign-up (runs on the apex). Creates the tenant company, its
    own Postgres schema, its own subdomain (<schema>.<BASE_DOMAIN>), the first
    owner user + membership, a real trial Subscription against a dynamic Plan
    (never a hardcoded label), and returns the workspace URL to redirect to."""

    company_name = serializers.CharField(max_length=255)
    # The workspace's web address, chosen by the user (the register page shows
    # a live preview + availability). Optional: falls back to the company name.
    subdomain = serializers.CharField(max_length=40, required=False, allow_blank=True)
    plan_code = serializers.CharField(max_length=30, default="starter")
    admin_first_name = serializers.CharField(max_length=150)
    admin_last_name = serializers.CharField(max_length=150)
    admin_email = serializers.EmailField()
    admin_password = serializers.CharField(min_length=8, write_only=True)
    contact_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate_admin_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_subdomain(self, value):
        if not value:
            return ""
        sub = subdomains.normalize(value)
        available, reason = subdomains.check(sub)
        if not available:
            raise serializers.ValidationError(reason)
        return sub

    def validate_plan_code(self, value):
        plan = Plan.objects.filter(code=value).first()
        if plan is None:
            raise serializers.ValidationError("Unknown plan.")
        return value

    def _unique_schema(self, name):
        base = slugify(name).replace("-", "_")[:40] or "tenant"
        schema, i = base, 1
        while Tenant.objects.filter(schema_name=schema).exists():
            i += 1
            schema = f"{base}_{i}"
        return schema

    def create(self, validated_data):
        plan = Plan.objects.get(code=validated_data["plan_code"])
        if validated_data.get("subdomain"):
            schema = validated_data["subdomain"].replace("-", "_")
        else:
            schema = self._unique_schema(validated_data["company_name"])
        tenant = Tenant(
            name=validated_data["company_name"], schema_name=schema,
            contact_email=validated_data["admin_email"],
            contact_phone=validated_data.get("contact_phone", ""),
        )
        tenant.save()  # provisions the schema
        domain = f"{schema.replace(chr(95), chr(45))}.{settings.BASE_DOMAIN}"  # underscores->hyphens
        Domain.objects.create(domain=domain, tenant=tenant, is_primary=True)

        with transaction.atomic():
            user = User(
                username=username_from_email(validated_data["admin_email"]),
                email=validated_data["admin_email"],
                first_name=validated_data["admin_first_name"],
                last_name=validated_data["admin_last_name"],
            )
            user.set_password(validated_data["admin_password"])
            user.save()
            Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")

        subscription = start_trial(tenant, plan)

        refresh = RefreshToken.for_user(user)
        refresh["is_platform_admin"] = user.is_platform_admin
        return {
            "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": schema, "plan": plan.code},
            "subscription": {"status": subscription.status, "trial_ends_at": subscription.trial_ends_at},
            "user": {"email": user.email, "role": "owner"},
            "subdomain": schema.replace("_", "-"),
            "workspace_domain": domain,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }

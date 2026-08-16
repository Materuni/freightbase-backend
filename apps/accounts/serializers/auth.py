from django.db import connection
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django_tenants.utils import get_public_schema_name

from apps.accounts.models import Membership


class LoginSerializer(TokenObtainPairSerializer):
    """Login on a tenant subdomain. The tenant is determined by the URL, so we
    just authenticate the user and confirm they're a member of THIS workspace."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop(self.username_field)
        self.fields["email"] = serializers.EmailField()

    def validate(self, attrs):
        attrs[self.username_field] = attrs.pop("email")
        super().validate(attrs)  # authenticates -> self.user
        tenant = getattr(self.context["request"], "tenant", None)
        if tenant is None or connection.schema_name == get_public_schema_name():
            raise serializers.ValidationError("Please sign in from your workspace subdomain.")
        membership = Membership.objects.filter(user=self.user, tenant=tenant, status="active").first()
        if membership is None:
            raise serializers.ValidationError("You do not have access to this workspace.")
        refresh = self.get_token(self.user)
        refresh["is_platform_admin"] = self.user.is_platform_admin
        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "email": self.user.email,
            "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": tenant.schema_name},
            "role": membership.role,
            "archetype": membership.archetype,
        }

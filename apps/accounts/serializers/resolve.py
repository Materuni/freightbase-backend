from django.contrib.auth import authenticate
from rest_framework import serializers
from apps.accounts.models import Membership, LoginHandoff


class ResolveWorkspaceSerializer(serializers.Serializer):
    """Apex sign-in, step one: verify identity (no tenant context yet — this
    runs on the public schema) and list every active workspace this user
    belongs to, each with a one-time code to complete sign-in there."""

    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(username=attrs["username"], password=attrs["password"])
        if user is None:
            raise serializers.ValidationError("Invalid username or password.")
        attrs["user"] = user
        return attrs

    def save(self):
        user = self.validated_data["user"]
        memberships = Membership.objects.select_related("tenant").filter(user=user, status="active")
        workspaces = []
        for m in memberships:
            if m.tenant.status != "active":
                continue
            domain = m.tenant.domains.filter(is_primary=True).first()
            if domain is None:
                continue
            handoff = LoginHandoff.issue(user, m.tenant)
            workspaces.append({
                "tenant_id": str(m.tenant.id),
                "tenant_name": m.tenant.name,
                "domain": domain.domain,
                "role": m.role,
                "code": handoff.code,
            })
        return workspaces

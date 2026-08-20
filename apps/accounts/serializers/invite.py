from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django_tenants.utils import schema_context
from rest_framework import serializers

from apps.accounts.models import User, Membership, LoginHandoff, WorkspaceInvite
from apps.accounts.serializers.team import apply_invite_payload
from apps.accounts.utils import username_from_email


class AcceptInviteSerializer(serializers.Serializer):
    code = serializers.CharField()
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)

    def validate_code(self, value):
        invite = WorkspaceInvite.objects.select_related("tenant").filter(code=value).first()
        if invite is None or not invite.is_valid:
            raise serializers.ValidationError("This invite link is invalid or has expired.")
        return value

    def validate(self, attrs):
        invite = WorkspaceInvite.objects.select_related("tenant").get(code=attrs["code"])
        existing = User.objects.filter(email__iexact=invite.email).first()
        if existing and Membership.objects.filter(user=existing, tenant=invite.tenant).exists():
            raise serializers.ValidationError("This invite has already been used.")
        if existing is None:
            if not (attrs.get("first_name") or "").strip() or not (attrs.get("last_name") or "").strip():
                raise serializers.ValidationError("First and last name are required.")
            if not attrs.get("password"):
                raise serializers.ValidationError({"password": "Password is required."})
            try:
                validate_password(attrs["password"], user=User(email=invite.email, username=invite.email))
            except DjangoValidationError as e:
                raise serializers.ValidationError({"password": list(e.messages)})
        attrs["invite"] = invite
        attrs["existing_user"] = existing
        return attrs

    def create(self, data):
        invite = data["invite"]
        tenant = invite.tenant
        with transaction.atomic():
            if data["existing_user"]:
                user = data["existing_user"]
                if data.get("first_name") and not user.first_name:
                    user.first_name = data["first_name"]
                if data.get("last_name") and not user.last_name:
                    user.last_name = data["last_name"]
                user.save()
            else:
                user = User(
                    username=username_from_email(invite.email),
                    email=invite.email,
                    first_name=data["first_name"],
                    last_name=data["last_name"],
                )
                user.set_password(data["password"])
                user.save()
            membership = Membership.objects.create(
                user=user, tenant=tenant, role=invite.role,
                archetype=invite.archetype or "none", status="active",
            )
            invite.mark_accepted()

        with schema_context(tenant.schema_name):
            apply_invite_payload(user, tenant, invite.payload)
            from apps.notifications.services import notify
            notify(
                user, f"You've joined {tenant.name}",
                f"You're now a {invite.role} on this workspace.", level="success", link="/team",
            )

        membership.refresh_from_db()
        handoff = LoginHandoff.issue(user, tenant)
        domain = tenant.domains.filter(is_primary=True).first() or tenant.domains.first()
        schema = tenant.schema_name
        workspace_domain = domain.domain if domain else f"{schema.replace('_', '-')}"
        return {
            "email": user.email,
            "role": membership.role,
            "subdomain": workspace_domain.split(".")[0],
            "workspace_domain": workspace_domain,
            "handoff_code": handoff.code,
            "tenant": {"id": str(tenant.id), "name": tenant.name},
        }

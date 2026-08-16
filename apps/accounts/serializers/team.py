from django.db import transaction
from rest_framework import serializers
from apps.accounts.models import User, Membership
from apps.accounts.utils import username_from_email


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user_id", "email", "display_name", "role", "archetype", "status", "created_at"]
        read_only_fields = ["id", "created_at"]


class InviteMemberSerializer(serializers.Serializer):
    """Add someone to this workspace by email.

    A user account is global — the same person can already belong to other
    tenants (that's the whole point of the workspace switcher). So inviting
    by email first checks whether an account with that email already exists:
      - if it does, this just creates a Membership for THIS tenant — no new
        account, no password needed, they sign in with what they already have.
      - if it doesn't, the caller must also supply a temporary password to
        create one (the frontend reveals this field after a first attempt
        comes back with needs_new_account=True).
    """

    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Membership.ROLE_CHOICES, default="staff")
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(min_length=8, required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        tenant = self.context["tenant"]
        existing = User.objects.filter(email__iexact=attrs["email"]).first()

        if existing:
            if Membership.objects.filter(user=existing, tenant=tenant).exists():
                raise serializers.ValidationError("This person is already a member of this workspace.")
            attrs["existing_user"] = existing
            return attrs

        if not attrs.get("password"):
            raise serializers.ValidationError({
                "needs_new_account": True,
                "detail": "No Freightbase account uses this email yet. "
                          "Provide a temporary password to create one.",
            })
        return attrs

    def create(self, data):
        tenant = self.context["tenant"]
        with transaction.atomic():
            if "existing_user" in data:
                user = data["existing_user"]
            else:
                user = User(
                    username=username_from_email(data["email"]),
                    email=data["email"],
                    first_name=data.get("first_name", ""),
                    last_name=data.get("last_name", ""),
                )
                user.set_password(data["password"])
                user.save()
            m = Membership.objects.create(user=user, tenant=tenant, role=data["role"], status="active")

        from apps.notifications.services import notify
        notify(
            user, f"You've been added to {tenant.name}",
            f"You're now a {data['role']} on this workspace.", level="success", link="/team",
        )
        return m

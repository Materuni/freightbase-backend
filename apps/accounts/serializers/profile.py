from rest_framework import serializers

from apps.accounts.models import Membership, User


class UpdateProfileSerializer(serializers.ModelSerializer):
    """Self-service profile fields a user may edit on their own account."""

    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone"]


def build_me_payload(user: User, tenant) -> dict:
    membership = (
        Membership.objects.filter(user=user, tenant=tenant, status="active").first()
        if tenant is not None
        else None
    )
    payload = {
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "display_name": user.display_name,
        "is_platform_admin": user.is_platform_admin,
        "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": tenant.schema_name} if tenant else None,
        "role": membership.role if membership else None,
        "archetype": membership.archetype if membership else None,
        "job_category_id": None,
        "job_category_name": None,
        "membership_status": membership.status if membership else None,
        "schema_status": tenant.schema_status if tenant is not None else None,
    }
    if tenant is not None and tenant.schema_status == "ready":
        from django_tenants.utils import schema_context
        from apps.departments.models.assignment import home_assignment_for

        with schema_context(tenant.schema_name):
            home = home_assignment_for(user)
            if home and home.job_category_id:
                payload["job_category_id"] = str(home.job_category_id)
                payload["job_category_name"] = home.job_category.name
    return payload

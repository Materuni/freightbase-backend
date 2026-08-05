from rest_framework import serializers
from apps.letters.models import Organization, Address


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "prefix", "country", "email", "phone", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class AddressSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = Address
        fields = ["id", "organization", "organization_name", "department", "city", "street_address",
                  "contact_person", "is_default", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

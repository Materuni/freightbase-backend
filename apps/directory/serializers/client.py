from rest_framework import serializers
from apps.directory.models import Client, ClientPersonnel

EDITABLE_CLIENT_STATUSES = ("active", "suspended")


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = [
            "id", "name", "email", "phone", "tin_number", "company_registration_number",
            "service_type", "city", "country", "physical_address", "postal_address",
            "preferred_payment_terms", "preferred_cargo_types",
            "logistics_contact_name", "logistics_contact_phone", "logistics_contact_email",
            "import_license_number", "preferred_bonded_warehouse",
            "notes", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"status": {"required": False}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Create still defaults to active; status is only writable on update.
        if self.instance is None:
            self.fields["status"].read_only = True

    def validate_status(self, value):
        if value not in EDITABLE_CLIENT_STATUSES:
            raise serializers.ValidationError("Status must be active or suspended.")
        return value


class ClientPersonnelSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClientPersonnel
        fields = [
            "id", "client", "name", "title", "phone", "email", "department",
            "contact_for_clearance", "contact_for_transportation", "contact_for_payment",
            "is_primary_contact", "notes", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

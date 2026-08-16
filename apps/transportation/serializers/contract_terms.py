from rest_framework import serializers
from apps.transportation.models import ContractTermTemplate, TripContractTerm


class ContractTermTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractTermTemplate
        fields = ["id", "name", "contract_term", "is_default", "display_order", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class TripContractTermSerializer(serializers.ModelSerializer):
    contract_term = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = TripContractTerm
        fields = ["id", "trip", "template", "contract_term", "display_order", "is_custom", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

    def validate(self, attrs):
        if not attrs.get("template") and not attrs.get("contract_term"):
            raise serializers.ValidationError("Either template or contract_term is required.")
        return attrs

    def create(self, validated_data):
        """Snapshot the template's text if none was supplied explicitly,
        so a later edit to the template doesn't retroactively change what
        an already-created trip's contract says."""
        template = validated_data.get("template")
        if template is not None and not validated_data.get("contract_term"):
            validated_data["contract_term"] = template.contract_term
            validated_data["is_custom"] = False
        else:
            validated_data["is_custom"] = template is None
        return super().create(validated_data)

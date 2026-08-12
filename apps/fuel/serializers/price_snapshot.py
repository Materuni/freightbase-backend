from rest_framework import serializers

from apps.fuel.models import FuelPriceSnapshot


class FuelPriceSnapshotSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)

    class Meta:
        model = FuelPriceSnapshot
        fields = [
            "id", "provider", "provider_name", "station", "currency", "price_per_liter",
            "effective_from", "effective_to", "reference_document", "notes",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

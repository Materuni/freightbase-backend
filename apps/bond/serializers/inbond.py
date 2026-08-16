from rest_framework import serializers
from apps.bond.models import InBondFile


class InBondFileSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)

    class Meta:
        model = InBondFile
        fields = ["id", "reference_number", "client", "client_name", "trip", "bond_account",
                  "bl_number", "tansad_number", "pad_number", "number_of_units",
                  "bond_transportation_date", "delivery_date", "bond_inforce_amount", "agency_fee",
                  "location", "close_status", "chassis_count", "released_count", "exited_count",
                  "status", "created_at", "updated_at"]
        read_only_fields = ["id", "reference_number", "chassis_count", "released_count",
                             "exited_count", "status", "created_at", "updated_at"]

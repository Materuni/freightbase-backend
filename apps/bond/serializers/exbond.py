from rest_framework import serializers
from apps.bond.models import ExBondFile


class ExBondFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExBondFile
        fields = ["id", "inbond_file", "pad_number", "exbond_tansad_number", "exbond_tansad_date",
                  "number_of_units", "released_date", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

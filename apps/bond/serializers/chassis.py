from rest_framework import serializers
from apps.bond.models import ChassisUnit


class ChassisUnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChassisUnit
        fields = ["id", "inbond_file", "exbond", "chassis_number", "cleared", "released", "released_at",
                  "exited", "exited_at", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "exbond", "cleared", "released_at", "exited_at", "status", "created_at", "updated_at"]

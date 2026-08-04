from rest_framework import serializers
from apps.billing.models import Plan


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "code", "name", "description", "monthly_price", "currency",
                  "user_cap", "is_featured"]

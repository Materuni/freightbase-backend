from rest_framework import serializers
from apps.billing.models import Subscription, Entitlement
from apps.billing.services import seats_used, has_entitlement
from .plan import PlanSerializer


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    seats_used = serializers.SerializerMethodField()
    entitlements = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = [
            "id", "plan", "status", "is_trial", "is_paid", "trial_started_at",
            "trial_ends_at", "current_period_end", "payment_method",
            "last_payment_at", "seats_used", "entitlements",
        ]
        read_only_fields = fields

    def get_seats_used(self, obj):
        return seats_used(obj.tenant)

    def get_entitlements(self, obj):
        return [
            {"code": e.code, "name": e.name, "description": e.description, "enabled": has_entitlement(obj.tenant, e.code)}
            for e in Entitlement.objects.all()
        ]

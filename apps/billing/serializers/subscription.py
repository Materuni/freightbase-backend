from rest_framework import serializers
from apps.billing.models import Subscription, Entitlement
from apps.billing.services import seats_used, has_entitlement
from .plan import PlanSerializer


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    seats_used = serializers.SerializerMethodField()
    entitlements = serializers.SerializerMethodField()
    next_plan = serializers.SerializerMethodField()
    payment_options = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = [
            "id", "plan", "status", "is_trial", "is_paid", "trial_started_at",
            "trial_ends_at", "current_period_end", "payment_method",
            "last_payment_at", "seats_used", "entitlements", "next_plan", "next_plan_at",
            "payment_options",
        ]
        read_only_fields = fields

    def get_seats_used(self, obj):
        return seats_used(obj.tenant)

    def get_entitlements(self, obj):
        return [
            {"code": e.code, "name": e.name, "description": e.description, "enabled": has_entitlement(obj.tenant, e.code)}
            for e in Entitlement.objects.all()
        ]

    def get_next_plan(self, obj):
        return {"code": obj.next_plan.code, "name": obj.next_plan.name} if obj.next_plan_id else None

    def get_payment_options(self, obj):
        from apps.billing.models import PlatformConfiguration
        from apps.billing.services.payments import CHECKOUT_MONTHS
        from apps.integrations.payments import online_payments_enabled, provider_label
        from django.conf import settings
        from apps.integrations.payments import get_provider
        online = online_payments_enabled()
        provider = get_provider() if online else None
        return {
            "flow": provider.flow if provider else "",
            "needs_phone": provider.needs_phone if provider else False,
            "networks": provider.networks if provider else [],
            "online": online,
            "provider": settings.PAYMENT_PROVIDER if online else "",
            "provider_label": provider_label(settings.PAYMENT_PROVIDER) if online else "",
            "months": list(CHECKOUT_MONTHS),
            "bank_instructions": PlatformConfiguration.get_solo().bank_instructions,
        }

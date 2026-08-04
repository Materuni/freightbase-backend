from django.contrib import admin
from apps.billing.models import (
    Plan, Entitlement, PlanEntitlement, TenantEntitlementOverride,
    PlatformConfiguration, Subscription,
)


class PlanEntitlementInline(admin.TabularInline):
    model = PlanEntitlement
    extra = 1


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    """The Plan Configuration Console — packaging/pricing is a data change
    here, never a code deploy."""
    list_display = ("name", "code", "monthly_price", "currency", "user_cap", "is_featured", "status")
    list_editable = ("monthly_price", "is_featured")
    list_filter = ("status", "is_featured")
    search_fields = ("name", "code")
    inlines = [PlanEntitlementInline]


@admin.register(Entitlement)
class EntitlementAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "status")
    search_fields = ("name", "code")


@admin.register(TenantEntitlementOverride)
class TenantEntitlementOverrideAdmin(admin.ModelAdmin):
    list_display = ("tenant", "entitlement", "enabled", "note", "created_at")
    list_filter = ("enabled",)
    search_fields = ("tenant__name", "entitlement__code")


@admin.register(PlatformConfiguration)
class PlatformConfigurationAdmin(admin.ModelAdmin):
    list_display = ("trial_duration_days", "updated_at")


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("tenant", "plan", "status", "is_trial", "trial_ends_at", "payment_method")
    list_filter = ("status", "is_trial", "payment_method")
    search_fields = ("tenant__name",)

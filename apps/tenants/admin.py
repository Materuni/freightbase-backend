from django.contrib import admin
from django_tenants.admin import TenantAdminMixin
from apps.tenants.models import Tenant, Domain


class DomainInline(admin.TabularInline):
    model = Domain
    extra = 0
    fields = ("domain", "is_primary")


@admin.register(Tenant)
class TenantAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = (
        "name",
        "schema_name",
        "plan",
        "company_size",
        "schema_status",
        "contact_phone",
        "contact_email",
        "status",
        "created_at",
    )
    list_filter = ("plan", "status", "schema_status", "company_size")
    search_fields = ("name", "schema_name", "contact_email", "contact_phone")
    readonly_fields = ("created_at", "updated_at")
    inlines = (DomainInline,)
    fieldsets = (
        (None, {"fields": ("name", "schema_name", "plan", "status")}),
        ("Company", {"fields": ("company_size", "contact_email", "contact_phone")}),
        ("Provisioning", {"fields": ("schema_status",)}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )
    ordering = ("-created_at",)


@admin.register(Domain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ("domain", "tenant", "is_primary")
    list_filter = ("is_primary",)
    search_fields = ("domain", "tenant__name", "tenant__schema_name")
    autocomplete_fields = ("tenant",)
    list_select_related = ("tenant",)

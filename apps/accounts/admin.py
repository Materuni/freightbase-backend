from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.accounts.models import User, Membership, WorkspaceInvite, OTPCode


class PhoneVerifiedFilter(admin.SimpleListFilter):
    title = "phone verified"
    parameter_name = "phone_verified"

    def lookups(self, request, model_admin):
        return (("yes", "Yes"), ("no", "No"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(phone_verified_at__isnull=False)
        if self.value() == "no":
            return queryset.filter(phone_verified_at__isnull=True)
        return queryset


class MembershipInline(admin.TabularInline):
    model = Membership
    fk_name = "user"
    extra = 0
    fields = ("tenant", "role", "archetype", "status")
    autocomplete_fields = ("tenant",)
    show_change_link = True


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = (
        "username",
        "email",
        "phone",
        "phone_verified",
        "display_name",
        "is_platform_admin",
        "is_staff",
        "is_active",
        "date_joined",
    )
    list_filter = (
        PhoneVerifiedFilter,
        "is_platform_admin",
        "is_staff",
        "is_superuser",
        "is_active",
        "date_joined",
    )
    search_fields = (*UserAdmin.search_fields, "phone", "id")
    ordering = ("-date_joined",)
    readonly_fields = ("id", "last_login", "date_joined")
    inlines = (MembershipInline,)
    fieldsets = UserAdmin.fieldsets + (
        ("Platform", {"fields": ("phone", "phone_verified_at", "is_platform_admin")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets

    @admin.display(boolean=True, description="Phone verified")
    def phone_verified(self, obj):
        return obj.phone_verified_at is not None

    @admin.display(description="Name")
    def display_name(self, obj):
        return obj.display_name


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "tenant", "role", "archetype", "status", "created_at")
    list_filter = ("role", "archetype", "status")
    search_fields = (
        "user__username",
        "user__email",
        "user__phone",
        "user__first_name",
        "user__last_name",
        "tenant__name",
        "tenant__schema_name",
    )
    autocomplete_fields = ("user", "tenant")
    list_select_related = ("user", "tenant")
    ordering = ("-created_at",)


@admin.register(WorkspaceInvite)
class WorkspaceInviteAdmin(admin.ModelAdmin):
    list_display = ("email", "tenant", "role", "expires_at", "accepted_at", "created_at")
    list_filter = ("role", "accepted_at")
    search_fields = ("email", "code", "tenant__name", "tenant__schema_name")
    autocomplete_fields = ("tenant",)
    list_select_related = ("tenant",)
    ordering = ("-created_at",)


@admin.register(OTPCode)
class OTPCodeAdmin(admin.ModelAdmin):
    list_display = ("phone", "purpose", "attempts", "expires_at", "consumed_at", "created_at")
    list_filter = ("purpose", "consumed_at", "created_at")
    search_fields = ("phone",)
    readonly_fields = ("code_hash", "created_at", "updated_at")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"

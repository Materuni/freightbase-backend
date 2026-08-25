from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.accounts.models import User, Membership, WorkspaceInvite, OTPCode


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "is_platform_admin", "is_staff")
    list_filter = ("is_platform_admin", "is_staff", "is_superuser")
    fieldsets = UserAdmin.fieldsets + (("Platform", {"fields": ("phone", "is_platform_admin")}),)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "tenant", "role", "archetype", "status")
    list_filter = ("role", "archetype", "status")


@admin.register(WorkspaceInvite)
class WorkspaceInviteAdmin(admin.ModelAdmin):
    list_display = ("email", "tenant", "role", "expires_at", "accepted_at")
    list_filter = ("role",)
    search_fields = ("email", "code")


@admin.register(OTPCode)
class OTPCodeAdmin(admin.ModelAdmin):
    list_display = ("phone", "purpose", "attempts", "expires_at", "consumed_at", "created_at")
    search_fields = ("phone",)

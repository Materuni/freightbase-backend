from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.accounts.models import User, Membership


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "is_platform_admin", "is_staff")
    list_filter = ("is_platform_admin", "is_staff", "is_superuser")
    fieldsets = UserAdmin.fieldsets + (("Platform", {"fields": ("phone", "is_platform_admin")}),)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "tenant", "role", "archetype", "status")
    list_filter = ("role", "archetype", "status")

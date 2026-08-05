from django.contrib import admin
from apps.letters.models import Organization, Address, LetterCategory, Letter


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "prefix", "country", "status")
    list_filter = ("country", "status")


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("organization", "department", "city", "is_default")


@admin.register(LetterCategory)
class LetterCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "status")


@admin.register(Letter)
class LetterAdmin(admin.ModelAdmin):
    list_display = ("reference_number", "sent_to", "category", "approval_status", "letter_date")
    list_filter = ("approval_status", "language")
    search_fields = ("reference_number", "subject")

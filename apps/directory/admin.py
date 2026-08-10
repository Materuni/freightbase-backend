from django.contrib import admin
from apps.directory.models import Client, ClientPersonnel


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("name", "service_type", "city", "status")
    list_filter = ("service_type", "status")
    search_fields = ("name", "tin_number")


@admin.register(ClientPersonnel)
class ClientPersonnelAdmin(admin.ModelAdmin):
    list_display = ("name", "client", "title", "is_primary_contact", "status")
    list_filter = ("contact_for_clearance", "contact_for_transportation", "contact_for_payment", "status")
    search_fields = ("name", "phone", "email")

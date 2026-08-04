from django.contrib import admin
from apps.directory.models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("name", "service_type", "city", "status")
    list_filter = ("service_type", "status")
    search_fields = ("name", "tin_number")

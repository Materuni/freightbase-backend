from django.contrib import admin
from apps.operations.models import ClearanceFile, Trip

@admin.register(ClearanceFile)
class ClearanceFileAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status",)



from django.contrib import admin
from apps.transportation.models import Trip, TruckAssignment


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    search_fields = ()
    list_filter = ("status", "trip_status")


@admin.register(TruckAssignment)
class TruckAssignmentAdmin(admin.ModelAdmin):
    list_display = ("trip", "vehicle", "driver", "assignment_status")
    list_filter = ("assignment_status",)

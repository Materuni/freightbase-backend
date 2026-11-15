from django.contrib import admin

from apps.sequences.models import NumberSequence


@admin.register(NumberSequence)
class NumberSequenceAdmin(admin.ModelAdmin):
    list_display = ("key", "year", "last_value", "updated_at")
    list_filter = ("key", "year")

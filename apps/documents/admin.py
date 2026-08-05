from django.contrib import admin
from apps.documents.models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "document_type", "content_type", "uploaded_by", "status")
    list_filter = ("document_type", "status")
    search_fields = ("original_filename", "description")

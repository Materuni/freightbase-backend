import django_filters

from apps.clearance.models import ClearanceFile


class ClearanceFileFilter(django_filters.FilterSet):
    # Thosmamis list filters workflow state as ``status``; keep ``file_status`` alias.
    status = django_filters.CharFilter(field_name="file_status")

    class Meta:
        model = ClearanceFile
        fields = ["file_type", "clearance_sub_type", "file_status", "priority", "client", "workflow_type", "status"]

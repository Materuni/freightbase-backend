from django.db.models import OuterRef, Subquery

import django_filters

from apps.clearance.models import ClearanceFile, ClearanceOperationalStatusEvent


class ClearanceFileFilter(django_filters.FilterSet):
    # Thosmamis list filters workflow state as ``status``; keep ``file_status`` alias.
    status = django_filters.CharFilter(field_name="file_status")
    bill_of_lading = django_filters.CharFilter(field_name="bl_number", lookup_expr="icontains")
    container_or_chasis = django_filters.CharFilter(lookup_expr="icontains")
    eta_date_after = django_filters.DateFilter(field_name="opened_date", lookup_expr="gte")
    eta_date_before = django_filters.DateFilter(field_name="opened_date", lookup_expr="lte")
    created_date_after = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_date_before = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    latest_clearance_status_id = django_filters.UUIDFilter(method="filter_latest_status")
    mine = django_filters.BooleanFilter(method="filter_mine")

    class Meta:
        model = ClearanceFile
        fields = [
            "file_year", "file_type", "clearance_sub_type", "file_status", "priority", "client",
            "workflow_type", "status", "assigned_to",
        ]

    def filter_latest_status(self, qs, name, value):
        if not value:
            return qs
        latest = ClearanceOperationalStatusEvent.objects.filter(
            file_id=OuterRef("pk"),
        ).order_by("-created_at")
        return qs.annotate(
            _latest_status_id=Subquery(latest.values("status_id")[:1]),
        ).filter(_latest_status_id=value)

    def filter_mine(self, qs, name, value):
        if not value:
            return qs
        request = getattr(self, "request", None)
        user = getattr(request, "user", None) if request else None
        if not user or not user.is_authenticated:
            return qs.none()
        return qs.filter(assigned_to=user)

from django.contrib.contenttypes.models import ContentType

import django_filters

from apps.branches.models import BranchTransaction
from apps.cash.models import CashRequest


class CashRequestFilter(django_filters.FilterSet):
    requested_by = django_filters.UUIDFilter(field_name="requested_by")
    preferred_payment_method = django_filters.CharFilter()
    currency = django_filters.CharFilter()
    branch = django_filters.UUIDFilter(field_name="branch")
    created_date_after = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_date_before = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    paid_date_after = django_filters.DateFilter(method="filter_paid_date_after")
    paid_date_before = django_filters.DateFilter(method="filter_paid_date_before")
    mine = django_filters.BooleanFilter(method="filter_mine")
    exclude_rejected = django_filters.BooleanFilter(method="filter_exclude_rejected")

    class Meta:
        model = CashRequest
        fields = ["approval_status", "payment_status", "category", "trip", "clearance_file"]

    def filter_mine(self, qs, name, value):
        if not value:
            return qs
        request = getattr(self, "request", None)
        user = getattr(request, "user", None) if request else None
        if not user or not user.is_authenticated:
            return qs.none()
        return qs.filter(requested_by=user)

    def filter_exclude_rejected(self, qs, name, value):
        if not value:
            return qs
        return qs.exclude(approval_status="rejected")

    def _paid_object_ids(self, lookup, value):
        ct = ContentType.objects.get_for_model(CashRequest)
        return list(
            BranchTransaction.objects.filter(
                source_content_type=ct,
                is_reversal=False,
                transaction_type__in=("expense", "external_payment"),
                **{lookup: value},
            ).values_list("source_object_id", flat=True)
        )

    def filter_paid_date_after(self, qs, name, value):
        return qs.filter(pk__in=self._paid_object_ids("created_at__date__gte", value))

    def filter_paid_date_before(self, qs, name, value):
        return qs.filter(pk__in=self._paid_object_ids("created_at__date__lte", value))

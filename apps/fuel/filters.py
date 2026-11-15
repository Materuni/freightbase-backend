import django_filters

from apps.fuel.models import FuelOrder


class FuelOrderFilter(django_filters.FilterSet):
    """Fuel order list filters: the status tabs, the order type (Thosmamis'
    "Order type": cargo trip, clearance file, office), the trip / file /
    truck / provider it belongs to, and when it was created or issued."""

    created_after = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_before = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    issued_after = django_filters.DateFilter(field_name="issued_at", lookup_expr="date__gte")
    issued_before = django_filters.DateFilter(field_name="issued_at", lookup_expr="date__lte")
    # "Awaiting my approval" tab: pending orders whose next level the signed-in user may decide.
    awaiting_me = django_filters.BooleanFilter(method="filter_awaiting_me")

    class Meta:
        model = FuelOrder
        fields = [
            "order_status", "order_source", "vehicle", "provider", "trip", "truck_assignment",
            "clearance_file", "office_asset", "payment_type", "currency",
        ]

    def filter_awaiting_me(self, queryset, name, value):
        if not value or self.request is None:
            return queryset
        from apps.cash.models import CashSystemConfiguration
        from apps.cash.permissions import can_approve_at_level, is_eligible_approver

        config = CashSystemConfiguration.get_or_create_default()
        if not is_eligible_approver(self.request, config):
            return queryset.none()
        pending = queryset.filter(order_status="pending").prefetch_related("approvals")
        allowed = {}
        ids = []
        for order in pending:
            level = order.next_required_level()
            if level is None:
                continue
            if level not in allowed:
                allowed[level] = can_approve_at_level(self.request, config, level)
            if allowed[level]:
                ids.append(order.pk)
        return queryset.filter(pk__in=ids)

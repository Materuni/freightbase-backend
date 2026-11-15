import django_filters

from apps.transportation.models import Trip


class TripFilter(django_filters.FilterSet):
    reference = django_filters.CharFilter(lookup_expr="icontains")
    destination = django_filters.CharFilter(lookup_expr="icontains")
    created_date_after = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_date_before = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Trip
        fields = ["trip_year", "trip_status", "direction", "client", "vehicle"]

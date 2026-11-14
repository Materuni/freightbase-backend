from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.sequences import registry, services
from apps.sequences.serializers import NumberSequenceSerializer, SetNextNumberSerializer


def _describe(spec, year):
    number = services.peek_next(spec.key, year)
    return {
        "key": spec.key,
        "label": spec.label,
        "year": year,
        "next_number": number,
        "next_formatted": spec.format_number(number, year),
    }


def _year_param(request):
    raw = request.query_params.get("year")
    if raw and raw.isdigit() and 2000 <= int(raw) <= 2100:
        return int(raw)
    return services.current_year()


class NumberSequenceListView(TenantScopedMixin, APIView):
    """The next number each numbered document will get this year."""

    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        summary="List document numbering (next number per document type)",
        parameters=[OpenApiParameter("year", int, description="Defaults to the current year.")],
        responses={200: NumberSequenceSerializer(many=True)},
    )
    def get(self, request):
        year = _year_param(request)
        return Response([_describe(spec, year) for spec in registry.all_specs()])


class NumberSequenceDetailView(TenantScopedMixin, APIView):
    """Set the next number for one document type — for a company that joins
    mid-year and carries on from its existing numbering. Owner/Admin/HOD."""

    permission_classes = [IsAuthenticated, IsTenantMember, IsOwnerOrHOD]

    @extend_schema(
        summary="Set the next number for a document type",
        request=SetNextNumberSerializer,
        responses={200: NumberSequenceSerializer},
    )
    def patch(self, request, key):
        spec = registry.get(key)
        if spec is None:
            return Response({"detail": "Unknown document type."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SetNextNumberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        year = serializer.validated_data.get("year") or services.current_year()
        try:
            services.set_next(key, year, serializer.validated_data["next_number"])
        except ValueError as exc:
            return Response({"next_number": [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_describe(spec, year))

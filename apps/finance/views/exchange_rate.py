from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.finance.models import ExchangeRateSetting


class ExchangeRateSettingSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source="updated_by.get_full_name", read_only=True, default=None)

    class Meta:
        model = ExchangeRateSetting
        fields = ["tzs_per_usd", "updated_by_name", "updated_at"]
        read_only_fields = ["updated_by_name", "updated_at"]

    def validate_tzs_per_usd(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError("Enter a rate above 0 (TZS for 1 USD).")
        return value


class ExchangeRateSettingView(APIView):
    """The workspace's default TZS/USD rate. Any member reads it (forms
    pre-fill from it); Owner/Admin/HOD change it, the same tier as the cash
    workflow settings. Changing it never touches files or trips already made:
    each keeps the rate it was created with."""

    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    @extend_schema(summary="Get the default exchange rate", responses={200: ExchangeRateSettingSerializer})
    def get(self, request):
        return Response(ExchangeRateSettingSerializer(ExchangeRateSetting.get_or_create_default()).data)

    @extend_schema(summary="Update the default exchange rate", request=ExchangeRateSettingSerializer,
                   responses={200: ExchangeRateSettingSerializer})
    def patch(self, request):
        setting = ExchangeRateSetting.get_or_create_default()
        serializer = ExchangeRateSettingSerializer(setting, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
        return Response(serializer.data)

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.letters.models import LetterCategory
from apps.letters.serializers import LetterCategorySerializer


class LetterCategoryViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = LetterCategorySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return LetterCategory.internal.all()

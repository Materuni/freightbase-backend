from rest_framework.permissions import BasePermission

from apps.core.permissions import IsFinance, IsOwnerOrHOD


class CanViewClient360(BasePermission):
    """Owner/Admin/HOD or Finance archetype -- matches Thosmamis's
    ClientOverviewView ("Visible to MD, Finance, HOD, or superuser").
    Reuses Module 1's existing role-archetype permission classes directly
    (design.md §5's explicit instruction), composed with OR rather than
    DRF's default AND, since `IsOwnerOrHOD`/`IsFinance` are separate
    classes here, not one combined check."""

    def has_permission(self, request, view):
        return IsOwnerOrHOD().has_permission(request, view) or IsFinance().has_permission(request, view)

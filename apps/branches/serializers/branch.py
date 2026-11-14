from rest_framework import serializers

from apps.branches.models import Branch


class BranchSerializer(serializers.ModelSerializer):
    """Balances are read-only here on purpose: the only legitimate way to
    move a Branch's balance is through a deposit/transfer that's cleared
    Finance-HOD approval (Phase C) — never a direct PATCH."""

    manager_name = serializers.SerializerMethodField()
    parent_branch_name = serializers.CharField(source="parent_branch.name", read_only=True, default=None)
    sub_branches_count = serializers.SerializerMethodField()
    authorized_users_count = serializers.SerializerMethodField()

    class Meta:
        model = Branch
        fields = [
            "id", "name", "branch_code", "country", "email", "phone", "physical_address",
            "balance_tzs", "balance_usd", "balance_kwacha",
            "is_head_office", "parent_branch", "parent_branch_name", "manager", "manager_name",
            "sub_branches_count", "authorized_users_count",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "balance_tzs", "balance_usd", "balance_kwacha", "created_at", "updated_at"]

    def get_manager_name(self, obj) -> str | None:
        manager = obj.manager
        return (manager.get_full_name() or manager.email) if manager else None

    # The list and detail views annotate both counts (one query for the
    # page); a branch serialized from anywhere else counts them here.
    def get_sub_branches_count(self, obj) -> int:
        annotated = getattr(obj, "sub_branches_total", None)
        return annotated if annotated is not None else Branch.objects.filter(parent_branch=obj).count()

    def get_authorized_users_count(self, obj) -> int:
        annotated = getattr(obj, "authorized_users_total", None)
        return annotated if annotated is not None else obj.authorized_users.count()

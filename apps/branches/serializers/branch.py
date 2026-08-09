from rest_framework import serializers

from apps.branches.models import Branch


class BranchSerializer(serializers.ModelSerializer):
    """Balances are read-only here on purpose: the only legitimate way to
    move a Branch's balance is through a deposit/transfer that's cleared
    Finance-HOD approval (Phase C) — never a direct PATCH."""

    class Meta:
        model = Branch
        fields = [
            "id", "name", "branch_code", "country", "email", "phone", "physical_address",
            "balance_tzs", "balance_usd", "balance_kwacha",
            "is_head_office", "parent_branch", "manager",
            "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "balance_tzs", "balance_usd", "balance_kwacha", "created_at", "updated_at"]

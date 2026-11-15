from django.contrib import admin
from apps.branches.models import Branch, BranchAuthorization, BranchTransaction


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "branch_code", "country", "is_head_office", "manager", "status")
    list_filter = ("country", "is_head_office", "status")
    search_fields = ("name", "branch_code")
    # Balances move only through recorded transactions (deposit, transfer,
    # payment, reversal). An edit here would change money with nothing in the
    # ledger behind it -- exactly what the balance check flags as a gap.
    readonly_fields = ("balance_tzs", "balance_usd", "balance_kwacha")


@admin.register(BranchAuthorization)
class BranchAuthorizationAdmin(admin.ModelAdmin):
    list_display = ("user", "branch", "created_at")


@admin.register(BranchTransaction)
class BranchTransactionAdmin(admin.ModelAdmin):
    list_display = ("branch", "transaction_type", "currency", "amount", "status", "created_at")
    list_filter = ("transaction_type", "currency", "status")

    # The ledger is an audit record: viewable, never edited or deleted here.
    # Corrections go through a reversal, which keeps both rows.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

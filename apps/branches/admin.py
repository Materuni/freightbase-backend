from django.contrib import admin
from apps.branches.models import Branch, BranchAuthorization, BranchTransaction


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "branch_code", "country", "is_head_office", "manager", "status")
    list_filter = ("country", "is_head_office", "status")
    search_fields = ("name", "branch_code")


@admin.register(BranchAuthorization)
class BranchAuthorizationAdmin(admin.ModelAdmin):
    list_display = ("user", "branch", "created_at")


@admin.register(BranchTransaction)
class BranchTransactionAdmin(admin.ModelAdmin):
    list_display = ("branch", "transaction_type", "currency", "amount", "status", "created_at")
    list_filter = ("transaction_type", "currency", "status")

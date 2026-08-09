from rest_framework.routers import DefaultRouter
from apps.branches.views import BranchViewSet, BranchTransactionViewSet

app_name = "branches"
router = DefaultRouter()
router.register("branches", BranchViewSet, basename="branch")
router.register("branch-transactions", BranchTransactionViewSet, basename="branch_transaction")
urlpatterns = router.urls

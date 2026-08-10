from rest_framework.routers import DefaultRouter
from apps.departments.views import DepartmentViewSet, JobCategoryViewSet

app_name = "departments"
router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("job-categories", JobCategoryViewSet, basename="job_category")
urlpatterns = router.urls

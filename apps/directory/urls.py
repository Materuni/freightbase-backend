from rest_framework.routers import DefaultRouter
from apps.directory.views.clients import ClientViewSet

app_name = "directory"
router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")
urlpatterns = router.urls

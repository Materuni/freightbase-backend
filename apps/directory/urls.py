from rest_framework.routers import DefaultRouter
from apps.directory.views.clients import ClientViewSet, ClientPersonnelViewSet

app_name = "directory"
router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")
router.register("client-personnel", ClientPersonnelViewSet, basename="clientpersonnel")
urlpatterns = router.urls

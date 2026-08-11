from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.directory.views.client_overview import ClientOverviewView
from apps.directory.views.clients import ClientViewSet, ClientPersonnelViewSet

app_name = "directory"
router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")
router.register("client-personnel", ClientPersonnelViewSet, basename="clientpersonnel")
urlpatterns = [
    path("clients/<uuid:pk>/overview/", ClientOverviewView.as_view(), name="client-overview"),
] + router.urls

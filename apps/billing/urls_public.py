from django.urls import path
from apps.billing.views import PublicPlansView

app_name = "billing_public"
urlpatterns = [
    path("plans/", PublicPlansView.as_view(), name="plans"),
]

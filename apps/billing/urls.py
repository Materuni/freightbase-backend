from django.urls import path
from apps.billing.views import MySubscriptionView, ChangePlanView

app_name = "billing"
urlpatterns = [
    path("subscription/", MySubscriptionView.as_view(), name="subscription"),
    path("change-plan/", ChangePlanView.as_view(), name="change_plan"),
]

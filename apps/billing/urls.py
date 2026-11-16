from django.urls import path
from apps.billing.views import (
    ChangePlanView, CheckoutDetailView, CheckoutsView, MySubscriptionView, PaymentHistoryView,
)

app_name = "billing"
urlpatterns = [
    path("subscription/", MySubscriptionView.as_view(), name="subscription"),
    path("change-plan/", ChangePlanView.as_view(), name="change_plan"),
    path("checkouts/", CheckoutsView.as_view(), name="checkouts"),
    path("checkouts/<uuid:pk>/", CheckoutDetailView.as_view(), name="checkout"),
    path("payments/", PaymentHistoryView.as_view(), name="payments"),
]

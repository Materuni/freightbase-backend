from django.urls import path
from apps.billing.views import PaymentWebhookView, PublicPlansView, SandboxCompleteView

app_name = "billing_public"
urlpatterns = [
    path("plans/", PublicPlansView.as_view(), name="plans"),
    # Payment providers call these on the API apex (no workspace, no login).
    path("billing/webhooks/<slug:provider>/", PaymentWebhookView.as_view(), name="payment_webhook"),
    path("billing/sandbox/complete/", SandboxCompleteView.as_view(), name="sandbox_complete"),
]

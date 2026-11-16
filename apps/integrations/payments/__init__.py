"""Online payment providers, behind one interface (same pattern as sms/ and
email/). Billing code only ever talks to `get_provider()`; adding Selcom,
AzamPay, ClickPesa, Pesapal... means adding one module here."""
from .base import CheckoutStart, PaymentProvider, ProviderStatus, WebhookResult
from .dispatcher import get_provider, online_payments_enabled, provider_label

__all__ = ["CheckoutStart", "PaymentProvider", "ProviderStatus", "WebhookResult",
           "get_provider", "online_payments_enabled", "provider_label"]

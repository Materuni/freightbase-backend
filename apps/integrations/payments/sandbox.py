"""A fake provider for development and tests. Its "checkout page" is the
app's own /billing/sandbox-checkout page with Pay / Fail buttons, which post
a webhook signed exactly like a real provider would. Never enabled unless
PAYMENT_PROVIDER=sandbox."""
import hashlib
import hmac
import json
import secrets

from django.conf import settings

from .base import CheckoutStart, PaymentProvider, ProviderStatus, WebhookResult

# The sandbox "provider's database": reference -> outcome. Kept on the
# Checkout row itself (provider_data) so it survives restarts.


def _secret() -> bytes:
    return (settings.PAYMENT_WEBHOOK_SECRET or settings.SECRET_KEY).encode()


def sign(body: bytes) -> str:
    return hmac.new(_secret(), body, hashlib.sha256).hexdigest()


class SandboxProvider(PaymentProvider):
    name = "sandbox"
    label = "Sandbox (test payments)"
    flow = "push"
    needs_phone = True
    networks = ["M-Pesa", "Mixx by Yas", "Airtel Money", "HaloPesa", "AzamPesa"]

    def start_checkout(self, checkout) -> CheckoutStart:
        # Like a real mobile-money push: nothing to open, the payer approves
        # on their phone. Here the Billing page shows Approve / Decline
        # buttons that play the phone (sandbox_complete).
        ref = f"SBX-{secrets.token_hex(6).upper()}"
        return CheckoutStart(provider_reference=ref,
                             instructions=f"Approve the payment prompt sent to {checkout.phone} (test: no money moves).",
                             raw={"ref": ref})

    def fetch_status(self, checkout) -> ProviderStatus:
        outcome = (checkout.provider_data or {}).get("sandbox_outcome", "pending")
        if outcome == "paid":
            return ProviderStatus("paid", amount=checkout.amount, currency=checkout.currency,
                                  transaction_id=f"{checkout.provider_reference}-TX", method="mobile_money",
                                  raw={"outcome": outcome})
        if outcome == "failed":
            return ProviderStatus("failed", failure_reason="The test payment was declined.", raw={"outcome": outcome})
        return ProviderStatus("pending", raw={"outcome": outcome})

    def parse_webhook(self, body: bytes, headers: dict) -> WebhookResult:
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return WebhookResult(False, error="Body is not JSON.")
        given = headers.get("x-sandbox-signature", "")
        ok = bool(given) and hmac.compare_digest(given, sign(body))
        return WebhookResult(ok, provider_reference=str(data.get("reference", "")),
                             event_type=str(data.get("event", "")), raw=data,
                             error="" if ok else "Signature didn't match.")

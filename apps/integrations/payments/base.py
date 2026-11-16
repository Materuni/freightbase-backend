"""What every payment provider adapter must do.

Flow: billing creates a Checkout row (our record) → provider.start_checkout()
returns where to send the payer and the provider's own reference → the payer
pays on the provider's page / phone → the provider calls our webhook →
provider.parse_webhook() verifies it → billing asks provider.fetch_status()
to confirm with the provider before giving any credit. fetch_status() is
also what the reconcile sweep uses when a webhook never arrives.
"""
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class CheckoutStart:
    provider_reference: str          # the provider's id for this payment
    redirect_url: str = ""           # hosted checkout page, if the provider has one
    instructions: str = ""           # e.g. "Approve the prompt on your phone"
    raw: dict = field(default_factory=dict)


@dataclass
class ProviderStatus:
    status: str                      # "pending" | "paid" | "failed" | "expired"
    amount: Decimal | None = None
    currency: str = ""
    transaction_id: str = ""         # the money movement's id (receipt), if different from the reference
    method: str = ""                 # "mobile_money" | "card" | "bank_transfer"
    failure_reason: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class WebhookResult:
    verified: bool                   # signature / origin checked
    provider_reference: str = ""
    event_type: str = ""
    raw: dict = field(default_factory=dict)
    error: str = ""


class PaymentProvider:
    name = "base"
    label = "Base"
    # "push": the payer stays on our Billing page and approves a PIN prompt
    # on their phone (AzamPay MNO checkout, Selcom wallet-payment).
    # "redirect": the payer goes to the provider's hosted page (cards, QR).
    flow = "push"
    needs_phone = True
    networks: list[str] = []

    def start_checkout(self, checkout) -> CheckoutStart:
        raise NotImplementedError

    def fetch_status(self, checkout) -> ProviderStatus:
        raise NotImplementedError

    def parse_webhook(self, body: bytes, headers: dict) -> WebhookResult:
        raise NotImplementedError

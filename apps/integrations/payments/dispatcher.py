from django.conf import settings

from .base import PaymentProvider
from .sandbox import SandboxProvider

_ADAPTERS: dict[str, type[PaymentProvider]] = {"sandbox": SandboxProvider}


def online_payments_enabled() -> bool:
    return bool(settings.PAYMENT_PROVIDER) and settings.PAYMENT_PROVIDER in _ADAPTERS


def get_provider(name: str | None = None) -> PaymentProvider:
    name = name or settings.PAYMENT_PROVIDER
    if name not in _ADAPTERS:
        raise LookupError(f"Payment provider “{name}” isn't set up.")
    return _ADAPTERS[name]()


def provider_label(name: str) -> str:
    if name == "manual":
        return "Recorded by hand"
    cls = _ADAPTERS.get(name)
    return cls.label if cls else name

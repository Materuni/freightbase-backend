"""Currency alias normalization, shared by the deposit/transfer serializers.

Branch.CURRENCY_BALANCE_FIELD_MAP maps both canonical codes and aliases
(Tsh/Dollar/Kwacha) to a balance field, for resolving an already-stored
transaction's currency to a balance field. This module handles the other
direction: normalizing *incoming* user input to a canonical code before
anything is stored, so BranchTransaction.currency (whose CHOICES are
canonical-only, matching Thosmamis) never ends up holding an alias.
"""
ALIAS_TO_CANONICAL = {
    "TZS": "TZS", "Tsh": "TZS",
    "USD": "USD", "Dollar": "USD",
    "ZMW": "ZMW", "Kwacha": "ZMW",
}


def normalize_currency(value):
    """Canonical currency code for `value` (accepting Thosmamis's aliases), or None if unrecognized."""
    return ALIAS_TO_CANONICAL.get(value)

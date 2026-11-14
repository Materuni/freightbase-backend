"""Numbers of the "CR-2026-0001" kind: a code, the year, and a counter.

One place for what six models each used to do on their own (and each got
wrong the same way — see NumberSequence and services.next_number).
"""
from django.db import transaction

from apps.sequences import registry
from apps.sequences.services import current_year, next_number


def _prefix(code, year):
    return f"{code}-{year}-"


def format_prefixed(code, number, year, width=4):
    return f"{_prefix(code, year)}{number:0{width}d}"


def register_prefixed(model, field, *, key, code, label, width=4):
    """Register model.field as a "<code>-<year>-<n>" sequence."""

    def highest_used(year):
        prefix = _prefix(code, year)
        # _base_manager: deleted and archived rows keep their numbers.
        values = model._base_manager.filter(**{f"{field}__startswith": prefix}).values_list(field, flat=True)
        return registry.highest_tail(values, prefix)

    return registry.register(
        key, label, highest_used=highest_used,
        format_number=lambda number, year: format_prefixed(code, number, year, width),
    )


def save_with_number(instance, field, *, key, code, save, width=4):
    """Give a new row the next number and save it, in one transaction: a
    failed save gives the number back. `save` is the model's own save."""
    year = current_year()
    with transaction.atomic():
        setattr(instance, field, format_prefixed(code, next_number(key, year), year, width))
        return save()

"""Hand out the next number of a per-year sequence, one at a time.

The counter row is locked (SELECT ... FOR UPDATE) until the caller's
transaction ends, so two requests can never be given the same number. Call
next_number() inside the same transaction.atomic() block that saves the row
using the number: if that save fails, the counter rolls back with it and no
number is skipped.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.sequences import registry
from apps.sequences.models import NumberSequence


def current_year():
    """The year in the platform's local time (not UTC, which is still last
    year for the first three hours of 1 January in Dar es Salaam)."""
    return timezone.localdate().year


def _locked_row(key, year):
    """The counter row for (key, year), locked. Created on first use, starting
    from the highest number already on a row so existing data keeps counting."""
    rows = NumberSequence.objects.select_for_update()
    row = rows.filter(key=key, year=year).first()
    if row is not None:
        return row
    spec = registry.get(key)
    start = spec.highest_used(year) if spec else 0
    try:
        with transaction.atomic():
            NumberSequence.objects.create(key=key, year=year, last_value=start)
    except IntegrityError:
        pass  # another request created it at the same moment
    return rows.get(key=key, year=year)


def next_number(key, year=None):
    """The next number for key in year. Must run inside a transaction."""
    year = year or current_year()
    with transaction.atomic():
        row = _locked_row(key, year)
        row.last_value += 1
        row.save(update_fields=["last_value", "updated_at"])
        return row.last_value


def peek_next(key, year=None):
    """What next_number() would return, without taking it."""
    year = year or current_year()
    row = NumberSequence.objects.filter(key=key, year=year).first()
    if row is not None:
        return row.last_value + 1
    spec = registry.get(key)
    return (spec.highest_used(year) if spec else 0) + 1


def set_next(key, year, next_value):
    """Make next_value the next number given out (a company joining mid-year
    carries on from its paper files). Refused if that number is already used."""
    next_value = int(next_value)
    if next_value < 1:
        raise ValueError("The next number must be 1 or more.")
    with transaction.atomic():
        row = _locked_row(key, year)
        spec = registry.get(key)
        used = spec.highest_used(year) if spec else 0
        if next_value <= used:
            raise ValueError(
                f"{used} is already in use for {year}. The next number must be {used + 1} or more."
            )
        row.last_value = next_value - 1
        row.save(update_fields=["last_value", "updated_at"])
        return row

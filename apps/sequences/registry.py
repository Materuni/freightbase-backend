"""The documents that are numbered, and how to find the highest number in use.

Each numbered model registers itself here (from its own module), so the
counter can be seeded from existing rows the first time it is used, and the
settings API can refuse a starting number that is already taken.
"""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class SequenceSpec:
    key: str
    label: str
    #: highest_used(year) -> the highest number already on a row, or 0.
    highest_used: Callable[[int], int]
    #: format_number(number, year) -> how the number is shown.
    format_number: Callable[[int, int], str]


_SPECS: dict[str, SequenceSpec] = {}


def register(key, label, highest_used, format_number):
    _SPECS[key] = SequenceSpec(key=key, label=label, highest_used=highest_used, format_number=format_number)
    return _SPECS[key]


def get(key):
    return _SPECS.get(key)


def all_specs():
    return [_SPECS[k] for k in sorted(_SPECS)]


def highest_tail(values, prefix):
    """Highest number at the end of 'PREFIX123'-style values, read as a number.

    Sorting the text instead would put 999 after 1000 for ever.
    """
    highest = 0
    for value in values:
        tail = (value or "")[len(prefix):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return highest

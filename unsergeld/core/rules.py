"""What each booking counts as."""

from collections.abc import Sequence

from unsergeld.core.merge import token
from unsergeld.model import Decision, Entry, Keyed, Rule


def categorise(
    flagged: Sequence[Keyed],
    rules: Sequence[Rule],
    decisions: Sequence[Decision],
) -> tuple[Entry, ...]:
    """Rules are not matched yet: all outgoing money is "Sonstiges"."""
    return tuple(_entry(each) for each in flagged)


def _entry(keyed: Keyed) -> Entry:
    booking = keyed.booking
    category = None
    if keyed.transfer:
        kind = "transfer"
    elif booking.amount < 0:
        kind, category = "spending", "Sonstiges"
    else:
        kind = "income"
    return Entry(booking, kind, category, token(keyed.key), keyed.doubts)

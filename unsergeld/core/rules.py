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
    said = {each.booking: each for each in decisions}
    return tuple(_entry(each, said.get(each.key)) for each in flagged)


def _entry(keyed: Keyed, decision: Decision | None) -> Entry:
    booking = keyed.booking
    transfer, doubts = keyed.transfer, keyed.doubts
    # What a user decided settles every doubt and wins over transfer detection.
    counts = None if decision is None else decision.counts
    if counts is not None:
        transfer, doubts = False, ()
    category = None
    if counts is False:
        kind = "excluded"
    elif transfer:
        kind = "transfer"
    elif booking.amount < 0:
        kind, category = "spending", "Sonstiges"
    else:
        kind = "income"
    return Entry(booking, kind, category, token(keyed.key), doubts)

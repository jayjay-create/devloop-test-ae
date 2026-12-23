"""What each booking counts as."""

import re
from collections.abc import Sequence

from unsergeld.core.merge import token
from unsergeld.model import Booking, Decision, Entry, Keyed, Rule


def categorise(
    flagged: Sequence[Keyed],
    rules: Sequence[Rule],
    decisions: Sequence[Decision],
) -> tuple[Entry, ...]:
    """Outgoing money that no rule matches is "Sonstiges"."""
    said = {each.booking: each for each in decisions}
    return tuple(_entry(each, rules, said.get(each.key)) for each in flagged)


def _holds(text: str, word: str) -> bool:
    """Whether word stands in text as a whole word or phrase, case ignored."""
    # [^\W_] is a letter or a digit: \w without the underscore.
    pattern = rf"(?<![^\W_]){re.escape(word.casefold())}(?![^\W_])"
    return re.search(pattern, text.casefold()) is not None


def matches(booking: Booking, rule: Rule) -> bool:
    """Whether the rule's word is in the counterparty or the purpose."""
    return _holds(booking.counterparty, rule.match) or _holds(
        booking.purpose, rule.match
    )


def _ruled(booking: Booking, rules: Sequence[Rule]) -> str | None:
    """The category a rule puts the booking into."""
    # The newest rule stands last and wins.
    for rule in reversed(rules):
        if matches(booking, rule):
            return rule.category
    return None


def _entry(keyed: Keyed, rules: Sequence[Rule], decision: Decision | None) -> Entry:
    booking = keyed.booking
    transfer, doubts = keyed.transfer, keyed.doubts
    # What a user decided settles every doubt and wins over transfer detection.
    counts = None if decision is None else decision.counts
    if counts is not None:
        transfer, doubts = False, ()
    # What a user said about this booking wins over every rule.
    own = None if decision is None else decision.category
    category = None
    if counts is False:
        kind = "excluded"
    elif transfer:
        kind = "transfer"
    elif booking.amount < 0:
        kind, category = "spending", own or _ruled(booking, rules) or "Sonstiges"
    else:
        category = own or _ruled(booking, rules)
        kind = "income" if category is None else "refund"
    return Entry(booking, kind, category, token(keyed.key), doubts)

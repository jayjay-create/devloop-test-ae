"""Which bookings move money between the users' own accounts."""

from collections import Counter
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import replace

from unsergeld.core.iban import normalise_iban
from unsergeld.model import Keyed, Own

_DAYS_APART = 3


def classify_transfers(
    keyed: Sequence[Keyed], own: Own, accounts: AbstractSet[str]
) -> tuple[Keyed, ...]:
    """Marks transfers and what may be one. accounts: those that have a statement."""
    ibans = {normalise_iban(iban) for iban in own.ibans}
    named = {}
    for index, each in enumerate(keyed):
        counter = each.booking.counter_iban
        if counter is not None and normalise_iban(counter) in ibans:
            named[index] = normalise_iban(counter)
    candidates = {
        index: _counter_bookings(keyed, keyed[index], iban, accounts)
        for index, iban in named.items()
    }
    claims = Counter(found for each in candidates.values() for found in each)
    paired, tied = set(), set()
    for found in candidates.values():
        if len(found) == 1 and claims[found[0]] == 1:
            paired.add(found[0])
        else:
            tied.update(found)
    names = {name.strip().casefold() for name in own.names} - {""}
    result = []
    for index, each in enumerate(keyed):
        if index in named or index in paired:
            each = replace(each, transfer=True, doubts=())
        else:
            doubts = list(each.doubts)
            if index in tied:
                doubts.append("transfer_tie")
            booking = each.booking
            if (
                booking.counter_iban is None
                and booking.counterparty.casefold() in names
            ):
                doubts.append("own_name")
            each = replace(each, doubts=tuple(doubts))
        result.append(each)
    return tuple(result)


def _counter_bookings(
    keyed: Sequence[Keyed], transfer: Keyed, iban: str, accounts: AbstractSet[str]
) -> list[int]:
    return [
        index
        for index, other in enumerate(keyed)
        if not other.booking.bank_has_counter_iban
        and other.booking.amount == -transfer.booking.amount
        and abs((other.booking.booked - transfer.booking.booked).days) <= _DAYS_APART
        and (iban not in accounts or other.account == iban)
    ]

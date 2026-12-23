"""One list of bookings out of exports that may overlap."""

from collections.abc import Iterable

from unsergeld.model import Booking, BookingKey, Statement


def merge(statements: Iterable[Statement]) -> tuple[tuple[BookingKey, Booking], ...]:
    """Equal rows count as often as the one file that holds most of them says."""
    held: dict[tuple, list[Booking]] = {}
    for statement in statements:
        groups: dict[tuple, list[Booking]] = {}
        for b in statement.bookings:
            group = (b.booked, b.value, b.amount, b.counterparty, b.purpose)
            groups.setdefault(group, []).append(b)
        for group, bookings in groups.items():
            if len(bookings) > len(held.get(group, [])):
                held[group] = bookings
    return tuple(
        (BookingKey(b.booked, b.value, b.amount, b.counterparty, b.purpose, n), b)
        for bookings in held.values()
        for n, b in enumerate(bookings, 1)
    )

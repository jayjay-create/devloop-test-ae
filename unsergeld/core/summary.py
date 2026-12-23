"""The figures of one month."""

from collections.abc import Sequence
from decimal import MAX_PREC, Decimal, localcontext

from unsergeld.model import (
    CATEGORIES,
    Booking,
    BookingKey,
    Category,
    Entry,
    Month,
    UnreadFile,
    View,
)


def _entry(booking: Booking) -> Entry:
    if booking.amount < 0:
        return Entry(booking, "spending", "Sonstiges")
    return Entry(booking, "income", None)


def summarise(
    keyed: Sequence[tuple[BookingKey, Booking]],
    month: Month,
    unread_files: tuple[UnreadFile, ...],
) -> View:
    months = tuple(sorted({Month.of(booking.booked) for _, booking in keyed}))
    entries = [
        _entry(booking)
        for _, booking in sorted(keyed, key=lambda item: item[0].booked, reverse=True)
        if Month.of(booking.booked) == month
    ]
    # Amounts are bounded, their sums are not: add them without rounding.
    with localcontext(prec=MAX_PREC):
        categories = []
        for name in CATEGORIES:
            own = tuple(entry for entry in entries if entry.category == name)
            spent = sum((-entry.booking.amount for entry in own), Decimal(0))
            categories.append(Category(name, spent, own))
        total = sum((category.spent for category in categories), Decimal(0))
    income = tuple(entry for entry in entries if entry.kind == "income")
    return View(month, months, tuple(categories), total, income, unread_files)

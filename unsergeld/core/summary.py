"""The figures of one month."""

from collections.abc import Sequence
from decimal import MAX_PREC, Decimal, localcontext

from unsergeld.model import CATEGORIES, Category, Entry, Month, UnreadFile, View


def summarise(
    entries: Sequence[Entry],
    month: Month,
    unread_files: tuple[UnreadFile, ...],
) -> View:
    newest = sorted(entries, key=lambda entry: entry.booking.booked, reverse=True)
    months = tuple(sorted({Month.of(entry.booking.booked) for entry in newest}))
    shown = [entry for entry in newest if Month.of(entry.booking.booked) == month]
    # Amounts are bounded, their sums are not: add them without rounding.
    with localcontext(prec=MAX_PREC):
        categories = []
        for name in CATEGORIES:
            own = tuple(entry for entry in shown if entry.category == name)
            spent = sum((-entry.booking.amount for entry in own), Decimal(0))
            categories.append(Category(name, spent, own))
        total = sum((category.spent for category in categories), Decimal(0))
    return View(
        month,
        months,
        tuple(categories),
        total,
        tuple(entry for entry in shown if entry.kind == "income"),
        unread_files,
        to_confirm=tuple(entry for entry in newest if entry.doubts),
        not_counted=tuple(
            entry for entry in shown if entry.kind in ("transfer", "excluded")
        ),
    )

"""The figures of one month."""

from collections.abc import Sequence
from decimal import MAX_PREC, Decimal, localcontext
from fractions import Fraction

from unsergeld.model import CATEGORIES, Category, Entry, Month, UnreadFile, View


def _state(spent: Decimal, budget: Decimal) -> str:
    # A budget of nothing is kept as long as nothing is spent.
    if spent >= budget and spent > 0:
        return "over"
    return "warning" if spent * 5 >= budget * 4 and spent > 0 else "ok"


def _urgency(category: Category) -> tuple[int, Fraction | float]:
    """Over before nearly used up before the rest, the first two by percentage."""
    if category.budget is None or category.state == "ok":
        return 2, 0
    rank = 0 if category.state == "over" else 1
    if not category.budget:
        return rank, -float("inf")
    return rank, -Fraction(category.spent) / Fraction(category.budget)


def summarise(
    entries: Sequence[Entry],
    budgets: tuple[tuple[str, Decimal], ...],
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
            budget = dict(budgets).get(name)
            state = None if budget is None else _state(spent, budget)
            categories.append(Category(name, spent, own, budget, state))
        total = sum((category.spent for category in categories), Decimal(0))
        covered = [
            (each, each.budget) for each in categories if each.budget is not None
        ]
        remaining = (
            sum((budget - each.spent for each, budget in covered), Decimal(0))
            if covered
            else None
        )
        # The sort is stable, so the rest keeps the order of CATEGORIES.
        categories.sort(key=_urgency)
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
        budgets=budgets,
        remaining=remaining,
    )

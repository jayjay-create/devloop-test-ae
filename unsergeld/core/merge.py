"""One list of bookings out of exports that may overlap."""

import hashlib
import json
from collections.abc import Iterable

from unsergeld.core.iban import normalise_iban
from unsergeld.model import Booking, BookingKey, Keyed, Statement


def merge(statements: Iterable[Statement]) -> tuple[Keyed, ...]:
    """Equal rows count as often as the one file that holds most of them says."""
    held: dict[tuple, list[tuple[Booking, str | None]]] = {}
    for statement in statements:
        account = statement.account_iban
        if account is not None:
            account = normalise_iban(account)
        groups: dict[tuple, list[Booking]] = {}
        for b in statement.bookings:
            group = (b.booked, b.value, b.amount, b.counterparty, b.purpose)
            groups.setdefault(group, []).append(b)
        for group, bookings in groups.items():
            rows = held.setdefault(group, [])
            for n, booking in enumerate(bookings):
                if n == len(rows):
                    rows.append((booking, account))
                elif rows[n][1] is None:
                    # One export names the account and an overlapping one does not.
                    rows[n] = (booking, account)
    return tuple(
        Keyed(
            BookingKey(b.booked, b.value, b.amount, b.counterparty, b.purpose, n),
            b,
            account,
        )
        for rows in held.values()
        for n, (b, account) in enumerate(rows, 1)
    )


def token(key: BookingKey) -> str:
    """Names a booking in a form. It is made anew each time and never stored."""
    parts = [
        key.booked.isoformat(),
        key.value.isoformat(),
        # "-25" and "-25,00" are the same amount.
        f"{key.amount:.2f}",
        key.counterparty,
        key.purpose,
        key.n,
    ]
    return hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()

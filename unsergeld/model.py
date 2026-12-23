"""The data the layers exchange."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NamedTuple

# The order the page shows them in where nothing else decides.
CATEGORIES = ("Wohnen", "Lebensmittel", "Mobilität", "Freizeit", "Sonstiges")


class Month(NamedTuple):
    year: int
    month: int

    @classmethod
    def of(cls, day: date) -> "Month":
        return cls(day.year, day.month)


@dataclass(frozen=True)
class Booking:
    booked: date
    value: date
    amount: Decimal  # signed, outflow negative
    counterparty: str  # may be empty
    purpose: str
    counter_iban: str | None  # None: not given (an empty field is None)
    bank_has_counter_iban: bool  # False for ING


@dataclass(frozen=True)
class Statement:
    account_iban: str | None  # from the preamble
    bookings: tuple[Booking, ...]  # pending rows already left out


@dataclass(frozen=True)
class BookingKey:
    """What makes two rows the same booking; n tells equal ones apart."""

    booked: date
    value: date
    amount: Decimal
    counterparty: str
    purpose: str
    n: int


@dataclass(frozen=True)
class Entry:
    booking: Booking
    kind: str  # "spending" or "income"
    category: str | None  # None for income


@dataclass(frozen=True)
class Category:
    name: str
    spent: Decimal
    entries: tuple[Entry, ...]  # newest first


@dataclass(frozen=True)
class UnreadFile:
    name: str
    reason: str  # German, with the line where there is one


@dataclass(frozen=True)
class View:
    month: Month
    months: tuple[Month, ...]  # those that have bookings, oldest first
    categories: tuple[Category, ...]
    total_spent: Decimal
    income: tuple[Entry, ...]  # newest first
    unread_files: tuple[UnreadFile, ...]

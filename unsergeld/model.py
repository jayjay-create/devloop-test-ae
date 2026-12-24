"""The data the layers exchange."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NamedTuple

# The order the page shows them in where nothing else decides.
CATEGORIES = ("Wohnen", "Lebensmittel", "Mobilität", "Freizeit", "Sonstiges")
# What a refund is put into to be income again: no category.
INCOME = "Einnahme"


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
class Keyed:
    """A booking of the merged list and what the pipeline has found out about it."""

    key: BookingKey
    booking: Booking
    account: str | None  # the IBAN its statement names, without blanks, upper case
    transfer: bool = False
    doubts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rule:
    match: str
    category: str


@dataclass(frozen=True)
class Decision:
    """What a user said about one booking; None where nothing was said."""

    booking: BookingKey
    counts: bool | None
    category: str | None


@dataclass(frozen=True)
class Own:
    ibans: tuple[str, ...] = ()
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Data:
    """What the data file holds."""

    rules: tuple[Rule, ...] = ()
    budgets: tuple[tuple[str, Decimal], ...] = ()
    decisions: tuple[Decision, ...] = ()
    own: Own = Own()


@dataclass(frozen=True)
class SetBudget:
    """For every month; None takes the budget away."""

    category: str
    amount: Decimal | None


@dataclass(frozen=True)
class SetOwn:
    """None keeps what is stored."""

    ibans: tuple[str, ...] | None
    names: tuple[str, ...] | None


@dataclass(frozen=True)
class Confirm:
    """This booking counts as shown."""

    token: str


@dataclass(frozen=True)
class Exclude:
    """It does not count: really a transfer or a duplicate."""

    token: str


@dataclass(frozen=True)
class Categorise:
    """A correction, or the assignment of incoming money."""

    token: str
    category: str


Command = Confirm | Exclude | Categorise | SetBudget | SetOwn


@dataclass(frozen=True)
class Entry:
    booking: Booking
    kind: str  # "spending", "refund", "income", "transfer" or "excluded"
    category: str | None  # None for what is neither spending nor refund
    token: str  # names the booking in forms
    doubts: tuple[str, ...]  # "similar", "transfer_tie", "own_name"


@dataclass(frozen=True)
class Category:
    name: str
    spent: Decimal
    entries: tuple[Entry, ...]  # newest first
    budget: Decimal | None = None
    state: str | None = None  # "ok", "warning" or "over"; None without a budget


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
    own_ibans: tuple[str, ...] = ()
    own_names: tuple[str, ...] = ()
    data_error: str = ""
    to_confirm: tuple[Entry, ...] = ()  # open doubts of all months, newest first
    not_counted: tuple[Entry, ...] = ()  # transfers and excluded, newest first
    budgets: tuple[tuple[str, Decimal], ...] = ()
    # What all budgets leave of the spending they cover; None without any budget.
    remaining: Decimal | None = None
    days_left: int | None = None  # those after today; None but for the current month

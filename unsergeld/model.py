"""The data the layers exchange."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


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

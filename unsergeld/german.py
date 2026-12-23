"""German input and output shared by the command line report and the page."""

import codecs
import csv
import io
import re
from collections.abc import Iterator
from decimal import Decimal


class InputError(Exception):
    """Input the program cannot read; the message is German and meant for the user."""


# German notation: dots only between groups of three digits, at most two decimals.
_AMOUNT = re.compile(r"-?([0-9]{1,3}(\.[0-9]{3})+|[0-9]+)(,[0-9]{1,2})?")
# Amounts with more significant digits are refused; 28 is Decimal's default precision.
_MAX_DIGITS = 28


def parse_amount(text: str) -> Decimal:
    text = text.strip()
    if not _AMOUNT.fullmatch(text):
        raise ValueError(text)
    amount = Decimal(text.replace(".", "").replace(",", "."))
    if len(amount.as_tuple().digits) > _MAX_DIGITS:
        raise ValueError(text)
    return amount


def format_amount(amount: Decimal) -> str:
    return f"{amount:,.2f}".translate(str.maketrans(",.", ".,"))


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        # A byte order mark would otherwise end up in the first column name.
        return data.removeprefix(codecs.BOM_UTF8).decode("cp1252")
    except UnicodeDecodeError:
        raise InputError("Die Datei ist weder UTF-8 noch Windows-kodiert") from None


def records(text: str) -> Iterator[tuple[int, list[str]]]:
    """The records with the physical line each one starts in."""
    # Strict rejects a quote that is never closed or has text behind the closing one.
    # A later quote at the end of a field still closes a stray one (valid CSV).
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=";", strict=True)
    start = 1
    try:
        for fields in reader:
            yield start, fields
            start = reader.line_num + 1
    except csv.Error:
        raise InputError(f"Zeile {start}: nicht lesbar") from None

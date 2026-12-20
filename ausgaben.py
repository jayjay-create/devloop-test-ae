import csv
import io
import re
import sys
from datetime import datetime
from decimal import Decimal
from itertools import zip_longest


class InputError(Exception):
    """Input the program cannot read; the message is German and meant for the user."""


# German notation: dots only between groups of three digits, at most two decimals.
_AMOUNT = re.compile(r"-?([0-9]{1,3}(\.[0-9]{3})+|[0-9]+)(,[0-9]{1,2})?")


def _amount(text: str) -> Decimal:
    text = text.strip()
    if not _AMOUNT.fullmatch(text):
        raise ValueError(text)
    return Decimal(text.replace(".", "").replace(",", "."))


def _format(amount: Decimal) -> str:
    return f"{amount:,.2f}".translate(str.maketrans(",.", ".,"))


def _largest_first(item: tuple) -> tuple:
    name, amount = item
    return -amount, name.casefold()


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def report(data: bytes) -> str:
    text = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=";")
    lines = ((reader.line_num, fields) for fields in reader if any(fields))
    header = [name.strip().casefold() for name in next(lines)[1]]
    rows = (
        (number, dict(zip_longest(header, fields, fillvalue="")))
        for number, fields in lines
    )
    months: dict[tuple[int, int], dict[str, tuple[str, Decimal]]] = {}
    for number, row in rows:
        try:
            date = datetime.strptime(row["datum"].strip(), "%d.%m.%Y")
        except ValueError:
            raise InputError(f"Zeile {number}: Datum ungültig") from None
        try:
            amount = _amount(row["betrag"])
        except ValueError:
            raise InputError(f"Zeile {number}: Betrag ungültig") from None
        name = row["kategorie"].strip()
        if not name:
            raise InputError(f"Zeile {number}: Kategorie fehlt")
        sums = months.setdefault((date.year, date.month), {})
        first_spelling, total = sums.get(name.casefold(), (name, Decimal(0)))
        sums[name.casefold()] = first_spelling, total + amount
    return _layout(months)


def _layout(months: dict) -> str:
    blocks = []
    for (year, month), sums in sorted(months.items()):
        rows = [
            (name, _format(total))
            for name, total in sorted(sums.values(), key=_largest_first)
        ]
        rows.append(
            ("Summe", _format(sum((total for _, total in sums.values()), Decimal(0))))
        )
        blocks.append((f"{month:02}.{year}", rows))
    all_rows = [row for _, rows in blocks for row in rows]
    name_width = max((len(name) for name, _ in all_rows), default=0)
    amount_width = max((len(amount) for _, amount in all_rows), default=0)
    return "\n".join(
        heading
        + "\n"
        + "".join(
            f"  {name:<{name_width}}  {amount:>{amount_width}}\n"
            for name, amount in rows
        )
        for heading, rows in blocks
    )


def main() -> None:
    with open(sys.argv[1], "rb") as file:
        data = file.read()
    sys.stdout.write(report(data))


if __name__ == "__main__":
    main()

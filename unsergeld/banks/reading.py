"""What the two exports have in common: a preamble, a header and rows under it."""

from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal

from unsergeld.german import InputError, parse_amount, records


class Table:
    """The records from the header on. Columns are found by name."""

    def __init__(
        self,
        preamble: list[tuple[int, list[str]]],
        line: int,
        names: list[str],
        lines: Iterator[tuple[int, list[str]]],
    ) -> None:
        self.preamble = preamble
        self.line = line
        self.names = names
        self._lines = lines

    def require(self, *columns: str) -> None:
        for column in columns:
            if column not in self.names:
                raise InputError(f"Zeile {self.line}: Spalte {column} fehlt")
            if self.names.count(column) > 1:
                raise InputError(f"Zeile {self.line}: Spalte {column} doppelt")

    def rows(self) -> Iterator[tuple[int, list[str]]]:
        """Every row that holds something, its fields trimmed."""
        for line, fields in self._lines:
            trimmed = [field.strip() for field in fields]
            if not any(trimmed):
                continue
            if len(trimmed) != len(self.names):
                raise InputError(f"Zeile {line}: falsche Anzahl Felder")
            yield line, trimmed


def find_table(text: str, first: str, second: tuple[str, ...]) -> Table | None:
    """The header is the record that starts with these names; None without one."""
    lines = records(text)
    preamble: list[tuple[int, list[str]]] = []
    for line, fields in lines:
        names = [name.strip() for name in fields]
        if len(names) > 1 and names[0] == first and names[1] in second:
            return Table(preamble, line, names, lines)
        preamble.append((line, names))
    return None


def read_date(text: str, pattern: str, line: int) -> date:
    try:
        return datetime.strptime(text, pattern).date()
    except ValueError:
        raise InputError(f"Zeile {line}: Datum ungültig") from None


def read_amount(text: str, line: int) -> Decimal:
    try:
        return parse_amount(text)
    except ValueError:
        raise InputError(f"Zeile {line}: Betrag ungültig") from None

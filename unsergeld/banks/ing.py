"""The CSV export of a current account at ING."""

from unsergeld.banks.reading import Table, find_table, read_amount, read_date
from unsergeld.german import InputError
from unsergeld.model import Booking, Statement

_DATE = "%d.%m.%Y"


def _account(table: Table) -> str | None:
    """The IBAN the preamble names, None without a row for it."""
    for line, fields in table.preamble:
        if fields[:1] == ["IBAN"]:
            if len(fields) < 2 or not fields[1]:
                raise InputError(f"Zeile {line}: IBAN fehlt")
            return fields[1]
    return None


class Ing:
    encoding = "cp1252"

    def read(self, text: str) -> Statement | None:
        table = find_table(text, "Buchung", ("Wertstellungsdatum", "Valuta"))
        if table is None:
            return None
        value_column = table.names[1]
        table.require(
            "Buchung",
            value_column,
            "Auftraggeber/Empfänger",
            "Verwendungszweck",
            "Betrag",
        )
        # "Währung" stands twice: after the balance and after the amount.
        currency = table.names.index("Betrag") + 1
        if table.names[currency : currency + 1] != ["Währung"]:
            raise InputError(f"Zeile {table.line}: Spalte Währung fehlt")
        bookings = []
        for line, fields in table.rows():
            row = dict(zip(table.names, fields, strict=True))
            if fields[currency] != "EUR":
                raise InputError(f"Zeile {line}: Währung ist nicht EUR")
            bookings.append(
                Booking(
                    booked=read_date(row["Buchung"], _DATE, line),
                    value=read_date(row[value_column], _DATE, line),
                    amount=read_amount(row["Betrag"], line),
                    counterparty=row["Auftraggeber/Empfänger"],
                    purpose=row["Verwendungszweck"],
                    counter_iban=None,
                    bank_has_counter_iban=False,
                )
            )
        return Statement(_account(table), tuple(bookings))

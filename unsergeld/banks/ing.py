"""The CSV export of a current account at ING."""

from unsergeld.banks.reading import find_table, read_amount, read_date
from unsergeld.german import InputError
from unsergeld.model import Booking, Statement

_DATE = "%d.%m.%Y"


class Ing:
    name = "ING"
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
        account = next((r[1] for r in table.preamble if r[:1] == ["IBAN"]), None)
        return Statement(account, tuple(bookings))

"""The CSV export of a current account at DKB."""

from datetime import date

from unsergeld.banks.reading import find_table, read_amount, read_date
from unsergeld.german import InputError
from unsergeld.model import Booking, Statement

# The column that names the other side, by the kind of booking.
_COUNTERPARTY = {
    "Eingang": "Zahlungspflichtige*r",
    "Ausgang": "Zahlungsempfänger*in",
}


def _date(text: str, line: int) -> date:
    year = "%Y" if len(text.rsplit(".", 1)[-1]) == 4 else "%y"
    return read_date(text, f"%d.%m.{year}", line)


class Dkb:
    name = "DKB"
    encoding = "utf-8-sig"

    def read(self, text: str) -> Statement | None:
        table = find_table(text, "Buchungsdatum", ("Wertstellung",))
        if table is None:
            return None
        table.require(
            "Buchungsdatum",
            "Wertstellung",
            "Status",
            *_COUNTERPARTY.values(),
            "Verwendungszweck",
            "Umsatztyp",
            "IBAN",
            "Betrag (€)",
        )
        bookings = []
        for line, fields in table.rows():
            row = dict(zip(table.names, fields, strict=True))
            if row["Status"] == "Vorgemerkt":
                continue
            if row["Status"] != "Gebucht":
                raise InputError(f"Zeile {line}: Status unbekannt")
            if row["Umsatztyp"] not in _COUNTERPARTY:
                raise InputError(f"Zeile {line}: Umsatztyp unbekannt")
            bookings.append(
                Booking(
                    booked=_date(row["Buchungsdatum"], line),
                    value=_date(row["Wertstellung"], line),
                    amount=read_amount(row["Betrag (€)"].removesuffix("€"), line),
                    counterparty=row[_COUNTERPARTY[row["Umsatztyp"]]],
                    purpose=row["Verwendungszweck"],
                    counter_iban=row["IBAN"] or None,
                    bank_has_counter_iban=True,
                )
            )
        first = table.preamble[0] if table.preamble else []
        account = first[1] if len(first) > 1 else ""
        return Statement(account or None, tuple(bookings))

import unittest
from datetime import date
from decimal import Decimal

from unsergeld.banks.dkb import Dkb
from unsergeld.banks.ing import Ing
from unsergeld.german import InputError
from unsergeld.model import Booking

ING_PREAMBLE = (
    "Umsatzanzeige;Datei erstellt am: 23.12.2026 10:00",
    "",
    "IBAN;DE00 0000 0000 0000 0000 00",
    "Kontoname;Girokonto",
    "Bank;ING",
    "Saldo;5.003,18;EUR",
    "",
    "Sortierung;Datum absteigend",
    "",
    "In der CSV-Datei finden Sie alle bereits gebuchten Umsätze.",
    "",
)
# The three header variants in use.
ING_CURRENT = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Referenz;Saldo;Währung;Betrag;Währung"
)
ING_SHORT = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung"
)
ING_OLD = (
    '"Buchung";"Valuta";"Auftraggeber/Empfänger";"Buchungstext";'
    '"Verwendungszweck";"Saldo";"Währung";"Betrag";"Währung"'
)

DKB_PREAMBLE = (
    '"Girokonto";"DE11111111111111111111"',
    '""',
    '"Kontostand vom 23.12.2026:";"4.093,32\xa0€"',
    '""',
)
DKB_COLUMNS = (
    "Buchungsdatum",
    "Wertstellung",
    "Status",
    "Zahlungspflichtige*r",
    "Zahlungsempfänger*in",
    "Verwendungszweck",
    "Umsatztyp",
    "IBAN",
    "Betrag (€)",
    "Gläubiger-ID",
    "Mandatsreferenz",
    "Kundenreferenz",
)


def text(*lines):
    return "".join(line + "\r\n" for line in lines)


def ing_text(header, *rows):
    return text(*ING_PREAMBLE, header, *rows)


def quoted(*fields):
    return ";".join(f'"{field}"' for field in fields)


def dkb_row(
    booked="03.12.26",
    value="04.12.26",
    status="Gebucht",
    payer="Erika Muster",
    payee="Beispielladen",
    purpose="Einkauf",
    kind="Ausgang",
    iban="DE22222222222222222222",
    amount="-12,50",
):
    fields = (booked, value, status, payer, payee, purpose, kind, iban, amount)
    return quoted(*fields, "", "", "")


def dkb_text(*rows, columns=DKB_COLUMNS):
    return text(*DKB_PREAMBLE, quoted(*columns), *rows)


def booking(
    booked, value, amount, counterparty, purpose, counter_iban=None, iban=False
):
    return Booking(
        booked, value, Decimal(amount), counterparty, purpose, counter_iban, iban
    )


ING_BOOKINGS = (
    booking(
        date(2026, 12, 3),
        date(2026, 12, 4),
        "-1234.56",
        "Beispiel Wohnen GmbH",
        "Miete; Dezember",
    ),
    booking(date(2026, 12, 1), date(2026, 11, 30), "2000.00", "Erika Muster", ""),
)


ING_ROW = "03.12.2026;04.12.2026;A;Lastschrift;B;-1,00;EUR"
# Preamble and header of the short variant: the first row is line 13, the second 14.
ING_SECOND_ROW = len(ING_PREAMBLE) + 3


class RejectionTest(unittest.TestCase):
    def assert_rejected(self, bank, content, message):
        with self.assertRaises(InputError) as raised:
            bank.read(content)
        self.assertEqual(str(raised.exception), message)

    def assert_ing_row_rejected(self, row, message):
        self.assert_rejected(
            Ing(),
            ing_text(ING_SHORT, ING_ROW, row),
            f"Zeile {ING_SECOND_ROW}: {message}",
        )

    def assert_dkb_row_rejected(self, row, message):
        # The header is line 5, so the second row is line 7.
        self.assert_rejected(Dkb(), dkb_text(dkb_row(), row), f"Zeile 7: {message}")

    def test_a_wrong_field_count_names_the_line(self):
        for row in (ING_ROW + ";x", ING_ROW + ";", ING_ROW.removesuffix(";EUR")):
            with self.subTest(row=row):
                self.assert_ing_row_rejected(row, "falsche Anzahl Felder")
        for row in (dkb_row() + ';""', dkb_row().removesuffix(';""')):
            with self.subTest(row=row):
                self.assert_dkb_row_rejected(row, "falsche Anzahl Felder")

    def test_a_pending_row_with_a_wrong_field_count_is_rejected_too(self):
        row = dkb_row(status="Vorgemerkt") + ';""'

        self.assert_dkb_row_rejected(row, "falsche Anzahl Felder")

    def test_an_unknown_status_names_the_line(self):
        for status in ("Storniert", "gebucht", ""):
            with self.subTest(status=status):
                self.assert_dkb_row_rejected(dkb_row(status=status), "Status unbekannt")

    def test_an_unknown_kind_of_booking_names_the_line(self):
        for kind in ("Umbuchung", "eingang", ""):
            with self.subTest(kind=kind):
                self.assert_dkb_row_rejected(dkb_row(kind=kind), "Umsatztyp unbekannt")

    def test_an_iban_row_without_an_iban_names_its_line(self):
        for row in ("IBAN", "IBAN;"):
            with self.subTest(row=row):
                preamble = (*ING_PREAMBLE[:2], row, *ING_PREAMBLE[3:])

                self.assert_rejected(
                    Ing(), text(*preamble, ING_SHORT, ING_ROW), "Zeile 3: IBAN fehlt"
                )

    def test_a_currency_other_than_eur_names_the_line(self):
        for currency in ("USD", ""):
            with self.subTest(currency=currency):
                self.assert_ing_row_rejected(
                    ING_ROW.removesuffix("EUR") + currency, "Währung ist nicht EUR"
                )

    def test_a_dkb_amount_in_another_currency_is_not_read(self):
        columns = tuple(name.replace("€", "$") for name in DKB_COLUMNS)

        self.assert_rejected(
            Dkb(),
            dkb_text(dkb_row(), columns=columns),
            "Zeile 5: Spalte Betrag (€) fehlt",
        )
        self.assert_dkb_row_rejected(dkb_row(amount="-1,00 $"), "Betrag ungültig")

    def test_an_unreadable_value_names_the_line(self):
        for old, new, message in (
            ("03.12.2026", "31.02.2026", "Datum ungültig"),
            ("04.12.2026", "04.12.26", "Datum ungültig"),
            ("-1,00", "-1.00", "Betrag ungültig"),
            ("-1,00", "-1,00 €", "Betrag ungültig"),
        ):
            with self.subTest(new=new):
                self.assert_ing_row_rejected(ING_ROW.replace(old, new), message)
        for row, message in (
            (dkb_row(booked="31.02.26"), "Datum ungültig"),
            (dkb_row(value=""), "Datum ungültig"),
            (dkb_row(amount=""), "Betrag ungültig"),
        ):
            with self.subTest(row=row):
                self.assert_dkb_row_rejected(row, message)

    def test_a_broken_quote_names_the_line(self):
        self.assert_ing_row_rejected('"' + ING_ROW, "nicht lesbar")

    def test_a_missing_column_names_the_line_of_the_header(self):
        header = ING_SHORT.replace("Verwendungszweck", "Zweck")

        self.assert_rejected(
            Ing(),
            ing_text(header),
            f"Zeile {len(ING_PREAMBLE) + 1}: Spalte Verwendungszweck fehlt",
        )
        columns = tuple(name for name in DKB_COLUMNS if name != "IBAN")
        self.assert_rejected(
            Dkb(), dkb_text(columns=columns), "Zeile 5: Spalte IBAN fehlt"
        )

    def test_a_duplicate_column_names_the_line_of_the_header(self):
        self.assert_rejected(
            Ing(),
            ing_text(ING_SHORT + ";Betrag;Währung"),
            f"Zeile {len(ING_PREAMBLE) + 1}: Spalte Betrag doppelt",
        )
        self.assert_rejected(
            Dkb(),
            dkb_text(columns=(*DKB_COLUMNS, "Status")),
            "Zeile 5: Spalte Status doppelt",
        )

    def test_an_amount_without_a_currency_column_after_it_is_rejected(self):
        header = ING_SHORT.removesuffix(";Währung")

        self.assert_rejected(
            Ing(),
            ing_text(header),
            f"Zeile {len(ING_PREAMBLE) + 1}: Spalte Währung fehlt",
        )


class IngTest(unittest.TestCase):
    def assert_read(self, header, *rows):
        statement = Ing().read(ing_text(header, *rows))

        self.assertIsNotNone(statement)
        self.assertEqual(statement.bookings, ING_BOOKINGS)
        self.assertEqual(statement.account_iban, "DE00 0000 0000 0000 0000 00")

    def test_the_current_header_is_read(self):
        self.assert_read(
            ING_CURRENT,
            "03.12.2026;04.12.2026; Beispiel Wohnen GmbH ;Lastschrift;"
            '"Miete; Dezember";;100,00;USD;-1.234,56;EUR',
            "01.12.2026;30.11.2026;Erika Muster;Gutschrift;;;9,00;USD;2.000,00;EUR",
        )

    def test_the_header_without_balance_and_reference_is_read(self):
        self.assert_read(
            ING_SHORT,
            "03.12.2026;04.12.2026;Beispiel Wohnen GmbH;Lastschrift;"
            '"Miete; Dezember";-1.234,56;EUR',
            "01.12.2026;30.11.2026;Erika Muster;Gutschrift;;2.000,00;EUR",
        )

    def test_the_older_header_with_valuta_is_read(self):
        self.assert_read(
            ING_OLD,
            "03.12.2026;04.12.2026;Beispiel Wohnen GmbH;Lastschrift;"
            '"Miete; Dezember";100,00;USD;-1.234,56;EUR',
            "01.12.2026;30.11.2026;Erika Muster;Gutschrift;;9,00;USD;2.000,00;EUR",
        )

    def test_another_header_is_not_this_banks(self):
        self.assertIsNone(Ing().read(dkb_text(dkb_row())))


class DkbTest(unittest.TestCase):
    def test_the_export_is_read(self):
        statement = Dkb().read(
            dkb_text(
                dkb_row(amount="-1.080 €", purpose=" Miete "),
                dkb_row(
                    booked="01.12.2026",
                    value="30.11.26",
                    kind="Eingang",
                    iban="",
                    amount="62,3",
                ),
            )
        )

        self.assertIsNotNone(statement)
        self.assertEqual(
            statement.bookings,
            (
                booking(
                    date(2026, 12, 3),
                    date(2026, 12, 4),
                    "-1080",
                    "Beispielladen",
                    "Miete",
                    "DE22222222222222222222",
                    True,
                ),
                booking(
                    date(2026, 12, 1),
                    date(2026, 11, 30),
                    "62.3",
                    "Erika Muster",
                    "Einkauf",
                    None,
                    True,
                ),
            ),
        )
        self.assertEqual(statement.account_iban, "DE11111111111111111111")

    def test_a_pending_row_is_left_out(self):
        statement = Dkb().read(
            dkb_text(
                dkb_row(status="Vorgemerkt", amount="-99,00"),
                dkb_row(amount="-1,00"),
            )
        )

        self.assertEqual(
            [entry.amount for entry in statement.bookings], [Decimal("-1.00")]
        )

    def test_empty_lines_change_nothing(self):
        self.assertEqual(
            Dkb().read(dkb_text("", dkb_row(), ";;")),
            Dkb().read(dkb_text(dkb_row())),
        )

    def test_another_header_is_not_this_banks(self):
        self.assertIsNone(Dkb().read(ing_text(ING_SHORT)))


if __name__ == "__main__":
    unittest.main()

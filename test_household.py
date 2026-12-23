import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from unsergeld.app import Household
from unsergeld.model import Month

ING_HEADER = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung"
)


def ing_row(day, amount, counterparty="Beispielladen", purpose="Einkauf"):
    return f"{day};{day};{counterparty};Lastschrift;{purpose};{amount};EUR"


class HouseholdTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.household = Household(self.folder, today=lambda: date(2026, 12, 23))

    def write(self, name, *rows):
        content = "".join(line + "\r\n" for line in (ING_HEADER, *rows))
        (self.folder / name).write_bytes(content.encode("cp1252"))

    def spent(self, month=None):
        return self.household.view(month).total_spent

    def test_outgoing_money_is_spent_and_incoming_is_income(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-10,00", "Bäckerei Beispiel"),
            ing_row("03.12.2026", "-0,50"),
            ing_row("04.12.2026", "2.000,00", "Erika Muster"),
        )

        view = self.household.view()

        self.assertEqual(view.total_spent, Decimal("10.50"))
        self.assertEqual(
            [(category.name, category.spent) for category in view.categories],
            [
                ("Wohnen", 0),
                ("Lebensmittel", 0),
                ("Mobilität", 0),
                ("Freizeit", 0),
                ("Sonstiges", Decimal("10.50")),
            ],
        )
        entries = view.categories[-1].entries
        self.assertEqual(
            [entry.booking.counterparty for entry in entries],
            ["Beispielladen", "Bäckerei Beispiel"],
        )
        self.assertEqual(
            [(entry.kind, entry.category) for entry in entries],
            [("spending", "Sonstiges")] * 2,
        )
        self.assertEqual(
            [(e.booking.counterparty, e.kind, e.category) for e in view.income],
            [("Erika Muster", "income", None)],
        )

    def test_sums_are_exact(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-" + "9" * 28),
            ing_row("03.12.2026", "-0,25"),
        )

        self.assertEqual(self.spent(), Decimal("9" * 28 + ".25"))

    def test_the_current_month_is_shown_unless_another_is_chosen(self):
        self.write(
            "a.csv",
            ing_row("30.11.2026", "-1,00"),
            ing_row("01.12.2026", "-2,00"),
            ing_row("01.12.2025", "-4,00"),
        )

        self.assertEqual(self.spent(), Decimal(2))
        self.assertEqual(self.spent(Month(2026, 11)), Decimal(1))
        self.assertEqual(
            self.household.view().months,
            (Month(2025, 12), Month(2026, 11), Month(2026, 12)),
        )

    def test_a_booking_in_two_overlapping_files_counts_once(self):
        self.write(
            "a.csv",
            ing_row("01.12.2026", "-1,00"),
            ing_row("02.12.2026", "-2,00"),
        )
        self.write(
            "b.csv",
            ing_row("02.12.2026", "-2,00"),
            ing_row("03.12.2026", "-4,00"),
        )

        self.assertEqual(self.spent(), Decimal(7))

    def test_two_equal_rows_in_one_file_count_twice(self):
        row = ing_row("01.12.2026", "-1,00")
        self.write("a.csv", row, row)
        self.write("b.csv", row)

        self.assertEqual(self.spent(), Decimal(2))

    def test_rows_that_differ_in_the_purpose_both_count(self):
        self.write("a.csv", ing_row("01.12.2026", "-1,00", purpose="eins"))
        self.write("b.csv", ing_row("01.12.2026", "-1,00", purpose="zwei"))

        self.assertEqual(self.spent(), Decimal(2))

    def test_an_ending_in_capitals_is_read(self):
        self.write("X.CSV", ing_row("01.12.2026", "-1,00"))
        self.write("notiz.txt", "kein Auszug")

        view = self.household.view()

        self.assertEqual(view.total_spent, Decimal(1))
        self.assertEqual(view.unread_files, ())

    def test_exports_of_both_banks_are_read_in_their_encodings(self):
        self.write("ing.csv", ing_row("01.12.2026", "-1,00", "Bäckerei"))
        (self.folder / "dkb.csv").write_bytes(
            (
                '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";'
                '"Zahlungsempfänger*in";"Verwendungszweck";"Umsatztyp";"IBAN";'
                '"Betrag (€)"\r\n'
                '"01.12.26";"01.12.26";"Gebucht";"";"Café";"x";"Ausgang";"";"-2"\r\n'
            ).encode("utf-8-sig")
        )

        view = self.household.view()

        self.assertEqual(view.unread_files, ())
        self.assertEqual(
            sorted(e.booking.counterparty for e in view.categories[-1].entries),
            ["Bäckerei", "Café"],
        )

    def assert_left_out(self, name, reason):
        """The file is named, and the good file beside it still counts."""
        self.write("gut.csv", ing_row("01.12.2026", "-1,00"))

        view = self.household.view()

        self.assertEqual(
            [(unread.name, unread.reason) for unread in view.unread_files],
            [(name, reason)],
        )
        self.assertEqual(view.total_spent, Decimal(1))

    def test_a_rejected_file_is_left_out_as_a_whole(self):
        self.write(
            "kaputt.csv",
            ing_row("02.12.2026", "-5,00"),
            ing_row("03.12.2026", "zwölf"),
        )

        self.assert_left_out("kaputt.csv", "Zeile 3: Betrag ungültig")

    def test_a_file_that_cannot_be_opened_is_listed(self):
        (self.folder / "ordner.csv").mkdir()

        self.assert_left_out("ordner.csv", "Datei kann nicht geöffnet werden")

    def test_a_file_with_an_unknown_header_is_listed(self):
        (self.folder / "fremd.csv").write_bytes(b"Datum;Betrag\r\n01.12.2026;1\r\n")

        self.assert_left_out("fremd.csv", "Zeile 1: Kopfzeile unbekannt")

    def test_a_file_that_no_encoding_decodes_is_listed(self):
        (self.folder / "binaer.csv").write_bytes(b"\x81\xff")

        self.assert_left_out("binaer.csv", "Zeile 1: Kopfzeile unbekannt")

    def test_a_new_statement_shows_on_the_next_view(self):
        self.assertEqual(self.spent(), Decimal(0))

        self.write("a.csv", ing_row("01.12.2026", "-1,00"))

        self.assertEqual(self.spent(), Decimal(1))


if __name__ == "__main__":
    unittest.main()

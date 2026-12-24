import copy
import json
import os
import stat
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from unsergeld.app import Household
from unsergeld.german import InputError
from unsergeld.model import (
    INCOME,
    Categorise,
    Confirm,
    Exclude,
    Month,
    SetBudget,
    SetOwn,
)
from unsergeld.store import Store

ING_HEADER = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung"
)


def ing_row(day, amount, counterparty="Beispielladen", purpose="Einkauf", value=None):
    return f"{day};{value or day};{counterparty};Lastschrift;{purpose};{amount};EUR"


DKB_HEADER = (
    '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";'
    '"Zahlungsempfänger*in";"Verwendungszweck";"Umsatztyp";"IBAN";"Betrag (€)"'
)


class HouseholdCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.today = lambda: date(2026, 12, 23)
        self.household = Household(
            self.folder,
            Store(self.folder / "unser-geld.json"),
            today=self.today,
        )

    def write(self, name, *rows):
        content = "".join(line + "\r\n" for line in (ING_HEADER, *rows))
        (self.folder / name).write_bytes(content.encode("cp1252"))

    def spent(self, month=None):
        return self.household.view(month).total_spent


class HouseholdTest(HouseholdCase):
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
        for first, second in (((row, row), (row,)), ((row,), (row, row))):
            with self.subTest(in_the_first_file=len(first)):
                self.write("a.csv", *first)
                self.write("b.csv", *second)

                self.assertEqual(self.spent(), Decimal(2))

    def test_rows_that_differ_in_the_purpose_both_count(self):
        self.write("a.csv", ing_row("01.12.2026", "-1,00", purpose="eins"))
        self.write("b.csv", ing_row("01.12.2026", "-1,00", purpose="zwei"))

        self.assertEqual(self.spent(), Decimal(2))

    def test_rows_that_differ_in_one_other_field_both_count(self):
        row = ing_row("02.12.2026", "-1,00")
        for field, other, total in (
            ("booked", ing_row("03.12.2026", "-1,00", value="02.12.2026"), 2),
            ("value", ing_row("02.12.2026", "-1,00", value="03.12.2026"), 2),
            ("amount", ing_row("02.12.2026", "-2,00"), 3),
            ("counterparty", ing_row("02.12.2026", "-1,00", "Anderer Laden"), 2),
        ):
            with self.subTest(field=field):
                self.write("a.csv", row)
                self.write("b.csv", other)

                self.assertEqual(self.spent(), Decimal(total))

    def test_an_ending_in_capitals_is_read(self):
        self.write("X.CSV", ing_row("01.12.2026", "-1,00"))
        self.write("notiz.txt", "kein Auszug")

        view = self.household.view()

        self.assertEqual(view.total_spent, Decimal(1))
        self.assertEqual(view.unread_files, ())

    def test_exports_of_both_banks_are_read_in_their_encodings(self):
        # The dash is a byte that latin-1 reads as another character, and the
        # UTF-8 bytes of "Á" include one that cp1252 cannot decode at all.
        self.write("ing.csv", ing_row("01.12.2026", "-1,00", "Bäckerei – Markt"))
        (self.folder / "dkb.csv").write_bytes(
            (
                '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";'
                '"Zahlungsempfänger*in";"Verwendungszweck";"Umsatztyp";"IBAN";'
                '"Betrag (€)"\r\n'
                '"01.12.26";"01.12.26";"Gebucht";"";"Café Ávila";"x";"Ausgang";"";"-2"\r\n'
            ).encode("utf-8-sig")
        )

        view = self.household.view()

        self.assertEqual(view.unread_files, ())
        self.assertEqual(
            sorted(e.booking.counterparty for e in view.categories[-1].entries),
            ["Bäckerei – Markt", "Café Ávila"],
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

    def test_a_companion_file_of_macos_is_skipped(self):
        self.write("a.csv", ing_row("01.12.2026", "-1,00"))
        (self.folder / "._a.csv").write_bytes(b"\x00\x05\x16\x07")

        view = self.household.view()

        self.assertEqual(view.unread_files, ())
        self.assertEqual(view.total_spent, Decimal(1))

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

    def test_a_damaged_data_file_is_reported_and_never_overwritten(self):
        self.write("a.csv", ing_row("01.12.2026", "-1,00"))
        path = self.folder / "unser-geld.json"
        good = {
            "version": 1,
            "rules": [{"type": "word", "match": "Laden", "category": "Wohnen"}],
            "budgets": {"Wohnen": "900.00"},
            "decisions": [
                {
                    "booking": {
                        "booked": "2026-12-01",
                        "value": "2026-12-01",
                        "amount": "-25.00",
                        "counterparty": "Erika Muster",
                        "purpose": "Umbuchung",
                        "n": 1,
                    },
                    "counts": True,
                    "category": None,
                }
            ],
            "own": {"ibans": ["DE00000000000000000000"], "names": ["Erika Muster"]},
        }
        path.write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(self.household.view().data_error, "")
        for damage, content in damaged(good):
            with self.subTest(damage=damage):
                path.write_bytes(content)

                view = self.household.view()

                self.assertIn("unser-geld.json ist beschädigt", view.data_error)
                self.assertEqual((view.months, view.categories), ((), ()))
                self.assertEqual(view.total_spent, 0)
                with self.assertRaisesRegex(InputError, "beschädigt"):
                    self.household.apply(SetOwn((), ("Alex Muster",)))
                self.assertEqual(path.read_bytes(), content)

    def test_a_data_file_that_may_not_be_read_is_not_called_damaged(self):
        self.write("a.csv", ing_row("01.12.2026", "-1,00"))
        self.household.apply(SetOwn((), ("Erika Muster",)))
        path = self.folder / "unser-geld.json"
        before = path.read_bytes()
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)

        view = self.household.view()

        self.assertIn("unser-geld.json kann nicht gelesen werden", view.data_error)
        self.assertNotIn("beschädigt", view.data_error)
        self.assertEqual((view.months, view.total_spent), ((), 0))
        with self.assertRaisesRegex(InputError, "kann nicht gelesen werden"):
            self.household.apply(SetOwn((), ()))
        path.chmod(0o600)
        self.assertEqual(path.read_bytes(), before)

    def test_a_rewritten_data_file_keeps_its_mode(self):
        path = self.folder / "unser-geld.json"
        self.household.apply(SetOwn((), ()))
        for mode in (0o660, 0o604):
            with self.subTest(mode=oct(mode)):
                path.chmod(mode)

                self.household.apply(SetOwn((), ("Erika Muster",)))

                self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)

    def test_a_new_data_file_has_the_mode_the_umask_gives(self):
        self.addCleanup(os.umask, os.umask(0o027))

        self.household.apply(SetOwn((), ()))

        path = self.folder / "unser-geld.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)


# Invented: the current account at ING, one at DKB and a second one at ING.
ING = "DE00000000000000000000"
DKB = "DE11111111111111111111"
OTHER = "DE33333333333333333333"


def dkb_row(day, amount, iban, counterparty="Erika Muster", purpose="Umbuchung"):
    kind = "Ausgang" if amount.startswith("-") else "Eingang"
    return (
        f'"{day}";"{day}";"Gebucht";"{counterparty}";"{counterparty}";'
        f'"{purpose}";"{kind}";"{iban}";"{amount}"'
    )


class AccountsCase(HouseholdCase):
    def ing(self, name, *rows, account=ING):
        lines = (f"IBAN;{account}", "", ING_HEADER, *rows)
        content = "".join(line + "\r\n" for line in lines)
        (self.folder / name).write_bytes(content.encode("cp1252"))

    def dkb(self, name, *rows, account=DKB):
        lines = (f'"Girokonto";"{account}"', '""', DKB_HEADER, *rows)
        content = "".join(line + "\r\n" for line in lines)
        (self.folder / name).write_bytes(content.encode("utf-8-sig"))

    def own(self, ibans=(ING, DKB), names=()):
        self.household.apply(SetOwn(ibans, names))


def named(entries):
    """Day, amount and doubts of each entry, oldest first."""
    return sorted(
        (e.booking.booked.day, int(e.booking.amount), *e.doubts) for e in entries
    )


def counted(view):
    entries = [e for category in view.categories for e in category.entries]
    return named((*entries, *view.income))


class TransferTest(AccountsCase):
    def test_the_own_ibans_and_names_are_kept(self):
        self.own((ING,), ("Erika Muster",))

        view = Household(self.folder, Store(self.folder / "unser-geld.json")).view()

        self.assertEqual((view.own_ibans, view.own_names), ((ING,), ("Erika Muster",)))

    def test_a_booking_to_an_own_iban_does_not_count(self):
        self.dkb("dkb.csv", dkb_row("10.12.26", "-100", "de00 0000 0000 0000 0000 00"))
        self.assertEqual(self.spent(), 100)

        self.own(("de000000 00000000000000",))

        view = self.household.view()
        self.assertEqual(view.total_spent, 0)
        self.assertEqual(named(view.not_counted), [(10, -100)])
        self.assertEqual([e.kind for e in view.not_counted], ["transfer"])
        self.assertEqual(view.own_ibans, (ING,))

    def test_the_counter_booking_within_three_days_does_not_count(self):
        self.own()
        for day in (7, 10, 13):
            with self.subTest(day=day):
                self.dkb("dkb.csv", dkb_row("10.12.26", "100", ING))
                self.ing("ing.csv", ing_row(f"{day:02}.12.2026", "-100,00"))

                view = self.household.view()

                self.assertEqual(counted(view), [])
                self.assertEqual(
                    named(view.not_counted), sorted([(10, 100), (day, -100)])
                )

    def test_the_three_days_lie_between_the_booking_dates(self):
        self.own()
        for value, day, left in (
            ("20.12.2026", 12, []),
            ("10.12.2026", 14, [(14, -100)]),
        ):
            with self.subTest(day=day):
                self.dkb("dkb.csv", dkb_row("10.12.26", "100", ING))
                self.ing(
                    "ing.csv",
                    ing_row(f"{day}.12.2026", "-100,00", value=value),
                )

                self.assertEqual(counted(self.household.view()), left)

    def test_a_booking_four_days_apart_counts(self):
        self.own()
        for day in (6, 14):
            with self.subTest(day=day):
                self.dkb("dkb.csv", dkb_row("10.12.26", "100", ING))
                self.ing("ing.csv", ing_row(f"{day:02}.12.2026", "-100,00"))

                view = self.household.view()

                self.assertEqual(counted(view), [(day, -100)])
                self.assertEqual(view.to_confirm, ())

    def test_another_amount_or_the_same_direction_is_no_counter_booking(self):
        self.own()
        self.dkb("dkb.csv", dkb_row("10.12.26", "-100", ING))
        self.ing(
            "ing.csv",
            ing_row("10.12.2026", "101,00"),
            ing_row("11.12.2026", "-100,00"),
        )

        view = self.household.view()

        self.assertEqual(counted(view), [(10, 101), (11, -100)])
        self.assertEqual(view.to_confirm, ())

    def test_two_candidates_for_one_transfer_count_and_are_doubtful(self):
        self.own()
        self.dkb("dkb.csv", dkb_row("10.12.26", "100", ING))
        self.ing(
            "ing.csv",
            ing_row("09.12.2026", "-100,00"),
            ing_row("11.12.2026", "-100,00"),
        )

        view = self.household.view()

        tied = [(9, -100, "transfer_tie"), (11, -100, "transfer_tie")]
        self.assertEqual(counted(view), tied)
        self.assertEqual(named(view.to_confirm), tied)
        self.assertEqual(named(view.not_counted), [(10, 100)])

    def test_one_counter_booking_for_two_transfers_counts_and_is_doubtful(self):
        self.own()
        self.dkb(
            "dkb.csv",
            dkb_row("09.12.26", "100", ING),
            dkb_row("11.12.26", "100", ING),
        )
        self.ing("ing.csv", ing_row("10.12.2026", "-100,00"))

        self.assertEqual(counted(self.household.view()), [(10, -100, "transfer_tie")])

    def test_a_candidate_that_another_transfer_claims_stays_doubtful(self):
        self.own()
        # The first reaches the booking of the 8th only, the second reaches both.
        self.dkb(
            "dkb.csv",
            dkb_row("06.12.26", "100", ING),
            dkb_row("10.12.26", "100", ING),
        )
        self.ing(
            "ing.csv",
            ing_row("08.12.2026", "-100,00"),
            ing_row("12.12.2026", "-100,00"),
        )

        self.assertEqual(
            counted(self.household.view()),
            [(8, -100, "transfer_tie"), (12, -100, "transfer_tie")],
        )

    def test_each_transfer_pairs_with_its_own_counter_booking(self):
        self.own()
        self.dkb(
            "dkb.csv",
            dkb_row("01.12.26", "100", ING),
            dkb_row("10.12.26", "100", ING),
        )
        self.ing(
            "ing.csv",
            ing_row("02.12.2026", "-100,00"),
            ing_row("11.12.2026", "-100,00"),
        )

        self.assertEqual(counted(self.household.view()), [])

    def test_a_dkb_booking_without_iban_is_no_counter_booking(self):
        self.own()
        self.dkb(
            "dkb.csv",
            dkb_row("10.12.26", "-100", ING),
            dkb_row("10.12.26", "100", ""),
        )

        view = self.household.view()

        self.assertEqual(counted(view), [(10, 100)])
        self.assertEqual(view.to_confirm, ())

    def test_only_the_account_the_iban_names_is_searched(self):
        self.own((ING, DKB, OTHER))
        self.dkb("dkb.csv", dkb_row("10.12.26", "100", "de00 0000 0000 0000 0000 00"))
        other = ing_row("10.12.2026", "-100,00", purpose="anderes Konto")
        self.ing("other.csv", other, account=OTHER)
        for rows, left in (
            ((), [(10, -100)]),
            ((ing_row("11.12.2026", "-100,00"),), [(10, -100)]),
        ):
            with self.subTest(rows=len(rows)):
                self.ing("ing.csv", *rows, account="DE00 0000 0000 0000 0000 00")

                view = self.household.view()

                self.assertEqual(counted(view), left)
                self.assertEqual(view.to_confirm, ())

    def test_an_account_without_a_statement_is_searched_everywhere(self):
        self.own((ING, DKB, OTHER))
        self.dkb("dkb.csv", dkb_row("10.12.26", "100", OTHER))
        self.ing("ing.csv", ing_row("10.12.2026", "-100,00"))

        self.assertEqual(counted(self.household.view()), [])

    def test_an_overlapping_export_without_iban_keeps_the_account_known(self):
        self.own()
        self.dkb("dkb.csv", dkb_row("10.12.26", "100", ING))
        row = ing_row("10.12.2026", "-100,00")
        self.ing("b.csv", row)
        for name in ("a.csv", "c.csv"):
            with self.subTest(without_iban=name):
                self.write(name, row)

                self.assertEqual(counted(self.household.view()), [])
                (self.folder / name).unlink()


class DoubtTest(AccountsCase):
    def token(self, purpose):
        view = self.household.view(Month(2026, 12))
        entries = [e for category in view.categories for e in category.entries]
        entries += [*view.income, *view.not_counted, *view.to_confirm]
        return next(e.token for e in entries if e.booking.purpose == purpose)

    def doubtful(self):
        return [
            (e.booking.purpose, *e.doubts) for e in self.household.view().to_confirm
        ]

    def test_another_purpose_on_an_equal_booking_is_doubtful(self):
        first = ing_row("01.12.2026", "-1,00", purpose="eins")
        second = ing_row("01.12.2026", "-1,00", purpose="zwei")
        for files in (([first, second],), ([first], [second])):
            with self.subTest(files=len(files)):
                for name, rows in zip(("a.csv", "b.csv"), files, strict=False):
                    self.write(name, *rows)

                self.assertEqual(
                    sorted(self.doubtful()),
                    [("eins", "similar"), ("zwei", "similar")],
                )
                self.assertEqual(self.spent(), 2)

    def test_bookings_that_differ_in_more_than_the_purpose_are_not_similar(self):
        row = ing_row("02.12.2026", "-1,00", purpose="eins")
        for field, other in (
            ("day", ing_row("03.12.2026", "-1,00", purpose="zwei")),
            ("amount", ing_row("02.12.2026", "-2,00", purpose="zwei")),
            ("sign", ing_row("02.12.2026", "1,00", purpose="zwei")),
            (
                "counterparty",
                ing_row("02.12.2026", "-1,00", "Anderer Laden", "zwei"),
            ),
        ):
            with self.subTest(field=field):
                self.write("a.csv", row, other)

                self.assertEqual(self.doubtful(), [])

    def test_similar_bookings_share_the_booking_date_and_not_the_value_date(self):
        first = ing_row("02.12.2026", "-1,00", purpose="eins")
        second = ing_row("02.12.2026", "-1,00", purpose="zwei", value="04.12.2026")
        self.write("a.csv", first, second)

        self.assertEqual(
            sorted(self.doubtful()), [("eins", "similar"), ("zwei", "similar")]
        )

    def test_an_excluded_booking_makes_no_other_similar(self):
        rows = [
            ing_row("02.12.2026", "-1,00", purpose=purpose)
            for purpose in ("eins", "zwei", "drei")
        ]
        self.write("a.csv", *rows)

        self.household.apply(Exclude(self.token("eins")))

        self.assertEqual(
            sorted(self.doubtful()), [("drei", "similar"), ("zwei", "similar")]
        )
        self.household.apply(Exclude(self.token("zwei")))
        self.assertEqual(self.doubtful(), [])
        self.assertEqual(self.spent(), 1)

    def test_two_equal_rows_are_not_doubtful(self):
        row = ing_row("02.12.2026", "-1,00")
        self.write("a.csv", row, row)

        self.assertEqual(self.doubtful(), [])

    def test_an_own_name_without_counter_iban_is_doubtful(self):
        self.own(names=("erika MUSTER", "Alex Muster"))
        self.write("ing.csv", ing_row("01.12.2026", "-1,00", "Erika Muster", "ing"))
        self.dkb(
            "dkb.csv",
            dkb_row("02.12.26", "-2", "", "ALEX muster", "ohne IBAN"),
            dkb_row("03.12.26", "-4", OTHER, "Alex Muster", "fremde IBAN"),
            dkb_row("04.12.26", "-8", ING, "Alex Muster", "eigene IBAN"),
            dkb_row("05.12.26", "-16", "", "Alex Musterfrau", "anderer Name"),
        )

        self.assertEqual(
            self.doubtful(), [("ohne IBAN", "own_name"), ("ing", "own_name")]
        )
        self.assertEqual(self.spent(), 23)

    def test_open_doubts_of_all_months_wait(self):
        self.own(names=("Erika Muster",))
        self.write("a.csv", ing_row("01.11.2026", "-1,00", "Erika Muster", "alt"))

        self.assertEqual(self.doubtful(), [("alt", "own_name")])

    def overlapping(self):
        self.own(names=("Erika Muster",))
        rows = (
            ing_row("02.12.2026", "-1,00", "Erika Muster", "eins"),
            ing_row("03.12.2026", "-2,00", "Erika Muster", "zwei"),
        )
        self.write("a.csv", *rows)
        return rows

    def test_a_confirmation_survives_rereading_and_an_overlapping_export(self):
        rows = self.overlapping()

        self.household.apply(Confirm(self.token("eins")))
        self.write("b.csv", *rows)
        self.household = Household(
            self.folder, Store(self.folder / "unser-geld.json"), today=self.today
        )

        self.assertEqual(self.doubtful(), [("zwei", "own_name")])
        self.assertEqual(self.spent(), 3)

    def test_an_exclusion_survives_rereading_and_an_overlapping_export(self):
        rows = self.overlapping()

        self.household.apply(Exclude(self.token("eins")))
        (self.folder / "a.csv").unlink()
        # The other export words the amount differently.
        self.write("b.csv", rows[0].replace("-1,00", "-1"), rows[1])

        view = self.household.view()
        self.assertEqual(view.total_spent, 2)
        self.assertEqual(self.doubtful(), [("zwei", "own_name")])
        self.assertEqual(
            [(e.booking.purpose, e.kind) for e in view.not_counted],
            [("eins", "excluded")],
        )

    def test_a_confirmation_takes_an_exclusion_back(self):
        self.overlapping()
        self.household.apply(Exclude(self.token("eins")))

        self.household.apply(Confirm(self.token("eins")))

        self.assertEqual(self.spent(), 3)
        self.assertEqual(self.household.view().not_counted, ())

    def test_a_confirmation_overrides_transfer_detection(self):
        self.own()
        self.dkb("dkb.csv", dkb_row("10.12.26", "-100", ING))
        self.assertEqual(self.spent(), 0)

        self.household.apply(Confirm(self.token("Umbuchung")))

        self.assertEqual(self.spent(), 100)
        self.assertEqual(self.household.view().not_counted, ())

    def test_a_decision_holds_for_one_of_two_equal_rows(self):
        row = ing_row("02.12.2026", "-1,00")
        self.write("a.csv", row, row)

        self.household.apply(Exclude(self.token("Einkauf")))

        self.assertEqual(self.spent(), 1)
        # The one still counted is named apart from the one left out.
        self.household.apply(Exclude(self.token("Einkauf")))

        self.assertEqual(self.spent(), 0)

    def test_a_token_that_matches_nothing_is_refused(self):
        self.overlapping()
        token = self.token("eins")
        (self.folder / "a.csv").unlink()
        before = (self.folder / "unser-geld.json").read_bytes()

        for command in (Confirm(token), Exclude("")):
            with self.assertRaisesRegex(InputError, "Buchung nicht mehr vorhanden"):
                self.household.apply(command)

        self.assertEqual((self.folder / "unser-geld.json").read_bytes(), before)

    def test_a_decision_keeps_what_else_the_file_holds(self):
        self.overlapping()
        path = self.folder / "unser-geld.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["rules"] = [{"type": "word", "match": "Laden", "category": "Wohnen"}]
        data["budgets"] = {"Wohnen": "900.00"}
        path.write_text(json.dumps(data), encoding="utf-8")

        self.household.apply(Confirm(self.token("eins")))
        self.household.apply(Exclude(self.token("eins")))
        self.own((ING,), ("Erika Muster",))

        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            (saved["rules"], saved["budgets"]), (data["rules"], data["budgets"])
        )
        self.assertEqual(len(saved["decisions"]), 1)
        self.assertIs(saved["decisions"][0]["counts"], False)

    def test_own_ibans_and_names_are_tidied(self):
        self.own((" de00 0000 0000 0000 0000 00 ", "", ING), (" Erika ", " ", "Erika"))

        view = self.household.view()

        self.assertEqual((view.own_ibans, view.own_names), ((ING,), ("Erika",)))

    def test_something_that_is_no_iban_is_refused(self):
        for text in ("Erika Muster", "DE00", "DE00 0000 0000 0000 0000 0!"):
            with self.subTest(text=text), self.assertRaisesRegex(InputError, "IBAN"):
                self.own((ING, text))

        self.assertEqual(self.household.view().own_ibans, ())


def damaged(good):
    """Every way the data file can be off, one at a time."""

    def change(*path, to):
        data = copy.deepcopy(good)
        target = data
        for step in path[:-1]:
            target = target[step]
        target[path[-1]] = to
        return json.dumps(data).encode()

    def without(*path):
        data = copy.deepcopy(good)
        target = data
        for step in path[:-1]:
            target = target[step]
        del target[path[-1]]
        return json.dumps(data).encode()

    key = ("decisions", 0, "booking")
    yield "no JSON", b"{"
    yield "not UTF-8", b"\xff"
    yield "not an object", b"[]"
    yield "too deep", b"[" * 100_000
    yield "a key twice", json.dumps(good).replace("{", '{"version": 1, ', 1).encode()
    yield "another version", change("version", to=2)
    yield "a version of another type", change("version", to=True)
    for part in (
        (),
        ("rules", 0),
        ("decisions", 0),
        key,
        ("own",),
    ):
        yield f"an unknown key in {part}", change(*part, "mehr", to=1)
    for part in (("own",), ("rules",), (*key, "n"), ("decisions", 0, "counts")):
        yield f"{part} missing", without(*part)
    yield "another rule type", change("rules", 0, "type", to="regex")
    yield "an unknown rule category", change("rules", 0, "category", to="Reisen")
    yield "a rule word that is none", change("rules", 0, "match", to=1)
    yield "an empty rule word", change("rules", 0, "match", to="")
    yield "rules that are no list", change("rules", to={})
    yield "an unknown budget category", change("budgets", "Reisen", to="1")
    yield "a budget as a number", change("budgets", "Wohnen", to=900)
    yield "a budget that is none", change("budgets", "Wohnen", to="NaN")
    yield "a budget below zero", change("budgets", "Wohnen", to="-1")
    yield "budgets that are no object", change("budgets", to=[])
    yield "a date that is none", change(*key, "booked", to="2026-13-01")
    yield "a date in another form", change(*key, "value", to="20261201")
    yield "an amount as a number", change(*key, "amount", to=-25)
    yield "an amount that is none", change(*key, "amount", to="1e3")
    yield "a counterparty that is no text", change(*key, "counterparty", to=None)
    yield "half a character", change(*key, "purpose", to="\ud800")
    yield "a count below one", change(*key, "n", to=0)
    yield "a count of another type", change(*key, "n", to=True)
    yield "counts as a number", change("decisions", 0, "counts", to=1)
    yield "an unknown category", change("decisions", 0, "category", to="Reisen")
    yield "two decisions for one booking", change("decisions", to=good["decisions"] * 2)
    yield "an IBAN that is no text", change("own", "ibans", to=[1])
    yield "names that are no list", change("own", "names", to="Erika")


class CategoryCase(HouseholdCase):
    def entries(self, month=None):
        """Every booking of the month that stands in a category or is income."""
        view = self.household.view(month)
        spent = [entry for category in view.categories for entry in category.entries]
        return [*spent, *view.income]

    def token_of(self, purpose, month=None):
        for entry in self.entries(month):
            if entry.booking.purpose == purpose:
                return entry.token
        self.fail(f"no booking {purpose}")

    def categorise(self, purpose, category, month=None):
        token = self.token_of(purpose, month)
        self.household.apply(Categorise(token, category))

    def sorted_into(self, month=None):
        return {e.booking.purpose: e.category for e in self.entries(month)}


class CategoriseTest(CategoryCase):
    def test_a_correction_moves_past_and_later_bookings_of_the_counterparty(self):
        self.write(
            "a.csv",
            ing_row("02.11.2026", "-1,00", "Beispielmarkt", "alt"),
            ing_row("02.12.2026", "-2,00", "Beispielmarkt", "heute"),
            ing_row("03.12.2026", "-4,00", "Kino Beispiel", "Film"),
        )

        self.categorise("heute", "Lebensmittel")
        self.write("b.csv", ing_row("04.12.2026", "-8,00", "Beispielmarkt", "neu"))

        self.assertEqual(
            self.sorted_into(),
            {"heute": "Lebensmittel", "neu": "Lebensmittel", "Film": "Sonstiges"},
        )
        self.assertEqual(self.sorted_into(Month(2026, 11)), {"alt": "Lebensmittel"})
        spent = {c.name: c.spent for c in self.household.view().categories}
        self.assertEqual(spent["Lebensmittel"], Decimal(10))
        self.assertEqual(spent["Sonstiges"], Decimal(4))

    def moved(self, name, counterparty="Anderswo", purpose="Kauf"):
        """Whether a rule for name takes a booking with these two texts."""
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-1,00", name, "Regel"),
            ing_row("03.12.2026", "-2,00", counterparty, purpose),
        )
        self.categorise("Regel", "Freizeit")
        return self.sorted_into()[purpose] == "Freizeit"

    def test_a_rule_word_matches_counterparty_or_purpose_ignoring_case(self):
        for name, texts in (
            ("Bahn", {"counterparty": "BAHN AG"}),
            ("Bahn", {"purpose": "Fahrt mit der bahn"}),
            ("Straßenbau", {"counterparty": "STRASSENBAU"}),
        ):
            with self.subTest(name=name, **texts):
                self.assertTrue(self.moved(name, **texts))

    def test_a_rule_word_matches_as_a_whole_word_only(self):
        for name, text, matched in (
            ("bahn", "Autobahn", False),
            ("bahn", "Bahnhof", False),
            ("bahn", "Bahn2", False),
            ("bahn", "Übahn", False),
            ("bahn", "S-Bahn", True),
            ("bahn", "Ticket_Bahn_Nord", True),
            ("bahn", "Autobahn und Bahn", True),
            ("Muster e.K.", "bei Muster e.K. gekauft", True),
            ("Muster e.K.", "Muster e.K.", True),
            ("Muster e.K.", "Muster eXKX", False),
        ):
            with self.subTest(name=name, text=text):
                self.assertIs(self.moved(name, purpose=text), matched)

    def income(self):
        return sorted(e.booking.purpose for e in self.household.view().income)

    def test_a_refund_turned_into_income_drops_every_rule_that_matches_it(self):
        self.write(
            "a.csv",
            ing_row("01.12.2026", "-1,00", "Beispiel AG", "Kantine"),
            ing_row("02.12.2026", "-2,00", "Firma", "Essen"),
            ing_row("03.12.2026", "-4,00", "Kino", "Karten"),
            ing_row("04.12.2026", "100,00", "Beispiel AG", "Gehalt Firma"),
            ing_row("05.12.2026", "200,00", "Beispiel AG", "Praemie"),
        )
        self.categorise("Kantine", "Lebensmittel")  # matches by counterparty
        self.categorise("Essen", "Freizeit")  # matches the salary by its purpose
        self.categorise("Karten", "Freizeit")
        self.assertEqual(self.income(), [])

        self.categorise("Gehalt Firma", INCOME)

        self.assertEqual(self.income(), ["Gehalt Firma", "Praemie"])
        self.assertEqual(self.rules(), [("Kino", "Freizeit")])

    def test_a_refund_of_its_own_turned_into_income_loses_its_category(self):
        self.write("a.csv", ing_row("04.12.2026", "4,00", "", "Bareinzahlung"))
        self.categorise("Bareinzahlung", "Freizeit")

        self.categorise("Bareinzahlung", INCOME)

        self.assertEqual(self.income(), ["Bareinzahlung"])
        data = json.loads((self.folder / "unser-geld.json").read_bytes())
        self.assertEqual([said["category"] for said in data["decisions"]], [None])

    def test_turning_a_doubtful_refund_into_income_settles_the_doubt(self):
        first = ing_row("02.12.2026", "4,00", "Alex Muster", "eins")
        self.write("a.csv", first)
        self.categorise("eins", "Freizeit")
        self.write("a.csv", first, ing_row("02.12.2026", "4,00", "Alex Muster", "zwei"))

        self.categorise("eins", INCOME)

        self.assertEqual(self.decisions(), [("eins", True, None)])

    def test_money_that_went_out_is_never_income(self):
        self.write("a.csv", ing_row("04.12.2026", "-4,00", "Kino", "Karten"))

        with self.assertRaisesRegex(InputError, "Keine Kategorie"):
            self.categorise("Karten", INCOME)

    def rules(self):
        data = json.loads((self.folder / "unser-geld.json").read_bytes())
        return [(rule["match"], rule["category"]) for rule in data["rules"]]

    def test_the_newest_rule_wins(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-1,00", "Beispielmarkt", "Einkauf"),
            ing_row("03.12.2026", "-2,00", "Kiosk", "Gutschein Beispielmarkt"),
        )

        self.categorise("Einkauf", "Lebensmittel")
        self.categorise("Gutschein Beispielmarkt", "Freizeit")

        # Both rules match the second booking, only the older one the first.
        self.assertEqual(
            self.sorted_into(),
            {"Einkauf": "Lebensmittel", "Gutschein Beispielmarkt": "Freizeit"},
        )

    def test_a_second_correction_for_a_counterparty_replaces_the_first(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-1,00", "Beispielmarkt", "eins"),
            ing_row("03.12.2026", "-2,00", "BEISPIELMARKT", "zwei"),
            ing_row("04.12.2026", "-4,00", "Kiosk", "drei"),
        )

        self.categorise("eins", "Lebensmittel")
        self.categorise("drei", "Freizeit")
        self.categorise("zwei", "Wohnen")

        self.assertEqual(
            self.rules(), [("Kiosk", "Freizeit"), ("BEISPIELMARKT", "Wohnen")]
        )
        self.assertEqual(
            self.sorted_into(),
            {"eins": "Wohnen", "zwei": "Wohnen", "drei": "Freizeit"},
        )

    def test_a_booking_without_counterparty_is_changed_alone(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-1,00", "", "Automat"),
            ing_row("02.12.2026", "-1,00", "", "Automat"),
            ing_row("03.12.2026", "-2,00", "", "Parkschein"),
        )

        self.categorise("Automat", "Mobilität")

        self.assertEqual(
            [(e.booking.purpose, e.category) for e in self.entries()],
            [
                ("Automat", "Mobilität"),
                ("Parkschein", "Sonstiges"),
                ("Automat", "Sonstiges"),
            ],
        )
        self.assertEqual(self.rules(), [])

    def incoming(self):
        return [
            (e.booking.purpose, e.kind, e.category)
            for e in self.entries()
            if e.booking.amount > 0
        ]

    def of_category(self, name):
        for category in self.household.view().categories:
            if category.name == name:
                return category.spent

    def test_incoming_money_with_a_rule_is_a_refund_and_lowers_the_category(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-10,00", "Beispielshop", "Kauf"),
            ing_row("03.12.2026", "4,00", "Beispielshop", "Gutschrift"),
            ing_row("04.12.2026", "2.000,00", "Erika Muster", "Gehalt"),
        )
        self.assertEqual(
            self.incoming(),
            [("Gehalt", "income", None), ("Gutschrift", "income", None)],
        )
        self.assertEqual(self.spent(), Decimal(10))

        self.categorise("Kauf", "Freizeit")

        self.assertEqual(
            sorted(self.incoming()),
            [("Gehalt", "income", None), ("Gutschrift", "refund", "Freizeit")],
        )
        self.assertEqual(self.of_category("Freizeit"), Decimal(6))
        self.assertEqual(self.spent(), Decimal(6))

    def test_incoming_money_is_assigned_to_a_category(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-10,00", "Kino", "Karten"),
            ing_row("03.12.2026", "4,00", "Erika Muster", "Anteil"),
        )
        self.categorise("Karten", "Freizeit")

        self.categorise("Anteil", "Freizeit")

        self.assertEqual(self.incoming(), [("Anteil", "refund", "Freizeit")])
        self.assertEqual(self.of_category("Freizeit"), Decimal(6))

    def test_incoming_money_without_counterparty_is_assigned_alone(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "4,00", "", "Einzahlung"),
            ing_row("03.12.2026", "1,00", "", "Zinsen"),
        )

        self.categorise("Einzahlung", "Wohnen")

        self.assertEqual(
            sorted(self.incoming()),
            [("Einzahlung", "refund", "Wohnen"), ("Zinsen", "income", None)],
        )
        self.assertEqual(self.of_category("Wohnen"), Decimal(-4))

    def decisions(self):
        data = json.loads((self.folder / "unser-geld.json").read_bytes())
        return [
            (each["booking"]["purpose"], each["counts"], each["category"])
            for each in data["decisions"]
        ]

    def waiting(self):
        return [e.booking.purpose for e in self.household.view().to_confirm]

    def test_correcting_a_doubtful_booking_settles_the_doubt(self):
        for name in ("Alex Muster", ""):
            with self.subTest(doubt="similar", counterparty=name):
                (self.folder / "unser-geld.json").unlink(missing_ok=True)
                self.write(
                    "a.csv",
                    ing_row("02.12.2026", "-1,00", name, "eins"),
                    ing_row("02.12.2026", "-1,00", name, "zwei"),
                )

                self.categorise("eins", "Freizeit")

                self.assertEqual(self.waiting(), ["zwei"])
                category = None if name else "Freizeit"
                self.assertEqual(self.decisions(), [("eins", True, category)])

        with self.subTest(doubt="own_name"):
            (self.folder / "unser-geld.json").unlink()
            self.write("a.csv", ing_row("02.12.2026", "-1,00", "Alex Muster", "Geld"))
            self.household.apply(SetOwn((), ("Alex Muster",)))
            self.assertEqual(self.waiting(), ["Geld"])

            self.categorise("Geld", "Freizeit")

            self.assertEqual(self.waiting(), [])
            self.assertEqual(self.decisions(), [("Geld", True, None)])

    def test_correcting_a_booking_without_a_doubt_says_nothing_about_counting(self):
        self.write("a.csv", ing_row("02.12.2026", "-1,00", "Kiosk", "Kauf"))

        self.categorise("Kauf", "Freizeit")

        self.assertEqual(self.decisions(), [])

    def test_a_bookings_own_category_beats_a_rule(self):
        for amount, kind in (("-4,00", "spending"), ("4,00", "refund")):
            with self.subTest(kind):
                (self.folder / "unser-geld.json").unlink(missing_ok=True)
                self.write(
                    "a.csv",
                    ing_row("02.12.2026", amount, "", "Kino Karten"),
                    ing_row("03.12.2026", "-9,00", "Kino", "Abo"),
                )
                self.categorise("Kino Karten", "Wohnen")

                self.categorise("Abo", "Freizeit")

                self.assertEqual(self.sorted_into()["Kino Karten"], "Wohnen")

    def test_a_new_category_keeps_that_a_confirmed_booking_counts(self):
        for name in ("Alex Muster", ""):
            with self.subTest(counterparty=name):
                (self.folder / "unser-geld.json").unlink(missing_ok=True)
                self.write(
                    "a.csv",
                    ing_row("02.12.2026", "-1,00", name, "eins"),
                    ing_row("02.12.2026", "-1,00", name, "zwei"),
                )
                self.household.apply(Confirm(self.token_of("eins")))

                self.categorise("eins", "Freizeit")

                said = {purpose: counts for purpose, counts, _ in self.decisions()}
                self.assertIs(said["eins"], True)

    def test_a_booking_that_became_doubtful_counts_once_categorised_again(self):
        first = ing_row("02.12.2026", "-1,00", "", "eins")
        self.write("a.csv", first)
        self.categorise("eins", "Freizeit")
        self.write("a.csv", first, ing_row("02.12.2026", "-1,00", "", "zwei"))

        self.categorise("eins", "Wohnen")

        self.assertEqual(self.decisions(), [("eins", True, "Wohnen")])

    def test_confirming_and_excluding_keep_the_category(self):
        self.write("a.csv", ing_row("02.12.2026", "-1,00", "", "eins"))
        self.categorise("eins", "Freizeit")
        token = self.token_of("eins")

        for command, counts in ((Exclude(token), False), (Confirm(token), True)):
            with self.subTest(counts=counts):
                self.household.apply(command)

                self.assertEqual(self.decisions(), [("eins", counts, "Freizeit")])

    def test_something_that_is_no_category_is_refused(self):
        self.write("a.csv", ing_row("02.12.2026", "-1,00", "Kiosk", "Kauf"))
        token = self.token_of("Kauf")
        for category, message in (
            ("", "Bitte eine Kategorie wählen"),
            ("freizeit", "Keine Kategorie: freizeit"),
        ):
            with self.subTest(category=category):
                with self.assertRaises(InputError) as raised:
                    self.household.apply(Categorise(token, category))

                self.assertEqual(str(raised.exception), message)
                self.assertFalse((self.folder / "unser-geld.json").exists())

    def test_a_category_for_a_booking_that_is_gone_is_refused(self):
        with self.assertRaisesRegex(InputError, "Buchung nicht mehr vorhanden"):
            self.household.apply(Categorise("0" * 64, "Wohnen"))


class BudgetTest(CategoryCase):
    def budget(self, category, amount):
        value = None if amount is None else Decimal(amount)
        self.household.apply(SetBudget(category, value))

    def category(self, name, month=None):
        categories = self.household.view(month).categories
        return next(each for each in categories if each.name == name)

    def state(self, name="Sonstiges", month=None):
        return self.category(name, month).state

    def test_a_category_warns_from_80_percent_and_is_over_from_100(self):
        self.budget("Sonstiges", "100")
        for amount, state in (
            ("-79,99", "ok"),
            ("-80,00", "warning"),
            ("-99,99", "warning"),
            ("-100,00", "over"),
            ("-150,00", "over"),
        ):
            with self.subTest(amount=amount):
                self.write("a.csv", ing_row("02.12.2026", amount))

                self.assertEqual(self.state(), state)
                self.assertEqual(self.category("Sonstiges").budget, Decimal(100))

    def test_money_that_comes_back_lowers_the_state(self):
        self.write("a.csv", ing_row("02.12.2026", "-100,00", "Kiosk", "Kauf"))
        self.budget("Freizeit", "100")
        self.categorise("Kauf", "Freizeit")
        self.assertEqual(self.state("Freizeit"), "over")
        for refund, state in (("0,01", "warning"), ("20,01", "ok")):
            with self.subTest(refund=refund):
                self.write("b.csv", ing_row("03.12.2026", refund, "Kiosk", "Zurück"))

                self.assertEqual(self.state("Freizeit"), state)

    def test_a_budget_of_nothing_is_over_once_something_is_spent(self):
        self.budget("Sonstiges", "0")
        self.assertEqual(self.state(), "ok")

        self.write("a.csv", ing_row("02.12.2026", "-0,01"))

        self.assertEqual(self.state(), "over")

    def test_a_budget_holds_for_earlier_months_and_can_be_taken_away(self):
        self.write(
            "a.csv",
            ing_row("02.10.2026", "-90,00"),
            ing_row("02.12.2026", "-10,00"),
        )
        october = Month(2026, 10)
        self.budget("Sonstiges", "100")

        self.assertEqual(self.state(month=october), "warning")
        self.assertEqual(self.state(), "ok")
        self.budget("Sonstiges", None)

        category = self.category("Sonstiges", october)
        self.assertEqual((category.budget, category.state), (None, None))

    def test_without_a_budget_there_is_no_warning(self):
        self.write("a.csv", ing_row("02.12.2026", "-9.000,00"))
        self.budget("Wohnen", "100")

        category = self.category("Sonstiges")

        self.assertEqual((category.budget, category.state), (None, None))

    def test_budgets_are_kept_in_the_data_file_and_replaced(self):
        self.budget("Wohnen", "900")
        self.budget("Freizeit", "50.5")
        self.budget("Wohnen", "950")

        view = Household(self.folder, Store(self.folder / "unser-geld.json")).view()

        self.assertEqual(
            dict(view.budgets),
            {"Wohnen": Decimal(950), "Freizeit": Decimal("50.5")},
        )

    def test_where_one_command_of_several_is_refused_nothing_is_saved(self):
        self.budget("Wohnen", "900")
        before = (self.folder / "unser-geld.json").read_bytes()

        with self.assertRaisesRegex(InputError, "Budget Freizeit: .*nicht negativ"):
            self.household.apply(
                SetBudget("Wohnen", Decimal(1000)),
                SetBudget("Freizeit", Decimal(-1)),
                SetOwn((), ("Erika Muster",)),
            )

        self.assertEqual((self.folder / "unser-geld.json").read_bytes(), before)

    def test_a_part_of_the_own_accounts_that_is_not_set_stays(self):
        self.household.apply(SetOwn(("DE00000000000000000000",), ("Erika Muster",)))

        self.household.apply(SetOwn(None, ("Alex Muster",)))
        self.assertEqual(self.household.view().own_ibans, ("DE00000000000000000000",))
        self.household.apply(SetOwn(("DE11111111111111111111",), None))

        view = self.household.view()
        self.assertEqual(view.own_ibans, ("DE11111111111111111111",))
        self.assertEqual(view.own_names, ("Alex Muster",))

    def test_a_budget_that_cannot_be_is_refused(self):
        self.budget("Wohnen", "900")
        before = (self.folder / "unser-geld.json").read_bytes()
        for command, message in (
            (SetBudget("Wohnen", Decimal("-0.01")), "nicht negativ"),
            (SetBudget("Reisen", Decimal(1)), "Keine Kategorie: Reisen"),
        ):
            with self.subTest(command=command):
                with self.assertRaisesRegex(InputError, message):
                    self.household.apply(command)

                after = (self.folder / "unser-geld.json").read_bytes()
                self.assertEqual(after, before)

    def test_what_is_left_is_the_budgets_minus_the_spending_they_cover(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-30,00", "Kino", "Karten"),
            # In a category without a budget, so it takes nothing away.
            ing_row("03.12.2026", "-7,00", "Kiosk", "Kauf"),
            ing_row("04.12.2026", "1.000,00", "Erika Muster", "Gehalt"),
        )
        self.categorise("Karten", "Freizeit")
        view = self.household.view()
        self.assertEqual((view.remaining, view.total_spent), (None, Decimal(37)))

        self.budget("Freizeit", "100")
        self.budget("Wohnen", "500")

        self.assertEqual(self.household.view().remaining, Decimal(570))
        self.write("b.csv", ing_row("05.12.2026", "-700,00", "Kino", "Mehr"))
        self.assertEqual(self.household.view().remaining, Decimal(-130))
        # Money that comes back to a budgeted category is left again.
        self.write("c.csv", ing_row("06.12.2026", "200,00", "Kino", "Zurück"))
        self.categorise("Zurück", "Freizeit")
        self.assertEqual(self.household.view().remaining, Decimal(70))

    def test_the_days_left_are_those_after_today_in_the_current_month(self):
        for today, month, days in (
            (date(2026, 12, 23), None, 8),
            (date(2026, 12, 31), None, 0),
            (date(2028, 2, 1), None, 28),
            (date(2026, 12, 23), Month(2026, 11), None),
            (date(2026, 12, 23), Month(2025, 12), None),
            (date(2026, 12, 23), Month(2027, 1), None),
        ):
            with self.subTest(today=today, month=month):
                household = Household(
                    self.folder,
                    Store(self.folder / "unser-geld.json"),
                    today=lambda day=today: day,
                )

                self.assertEqual(household.view(month).days_left, days)

    def test_today_is_read_once_so_that_midnight_does_not_split_a_view(self):
        days = iter((date(2026, 12, 31), date(2027, 1, 1)))
        household = Household(
            self.folder,
            Store(self.folder / "unser-geld.json"),
            today=lambda: next(days),
        )

        view = household.view()

        self.assertEqual((view.month, view.days_left), (Month(2026, 12), 0))

    def test_a_used_up_budget_of_nothing_stands_first(self):
        self.budget("Wohnen", "10")
        self.budget("Freizeit", "0")
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-100,00", "", "Haus"),
            ing_row("03.12.2026", "-0,01", "", "Kino"),
        )
        self.categorise("Haus", "Wohnen")
        self.categorise("Kino", "Freizeit")

        names = [each.name for each in self.household.view().categories]

        self.assertEqual(names[:2], ["Freizeit", "Wohnen"])

    def test_a_budget_of_minus_nothing_is_kept_without_its_sign(self):
        self.budget("Wohnen", "-0")

        kept = json.loads((self.folder / "unser-geld.json").read_bytes())

        self.assertEqual(kept["budgets"], {"Wohnen": "0"})

    def test_over_comes_first_then_warning_each_by_percentage(self):
        # Neither the euros spent nor those above the budget give the same order.
        for category, budget, spent in (
            ("Wohnen", "1000", "810"),
            ("Lebensmittel", "100", "1"),
            ("Mobilität", "1000", "1100"),
            ("Freizeit", "10", "9"),
            ("Sonstiges", "10", "20"),
        ):
            self.budget(category, budget)
            self.write(
                f"{category}.csv",
                ing_row("02.12.2026", f"-{spent},00", "", category),
            )
            if category != "Sonstiges":
                self.categorise(category, category)
        # Before the money that came back, Mobilität stood at 310 percent.
        self.write(
            "Mobilität.csv",
            ing_row("02.12.2026", "-3.100,00", "", "Mobilität"),
            ing_row("03.12.2026", "2.000,00", "", "Zurück"),
        )
        self.categorise("Mobilität", "Mobilität")
        self.categorise("Zurück", "Mobilität")

        names = [each.name for each in self.household.view().categories]

        self.assertEqual(
            names,
            ["Sonstiges", "Mobilität", "Freizeit", "Wohnen", "Lebensmittel"],
        )

    def test_the_rest_keeps_its_order(self):
        self.write(
            "a.csv",
            ing_row("02.12.2026", "-1,00", "", "Haus"),
            ing_row("03.12.2026", "-70,00", "", "Bahn"),
        )
        self.categorise("Haus", "Lebensmittel")
        self.categorise("Bahn", "Freizeit")
        for name in ("Lebensmittel", "Freizeit"):
            self.budget(name, "100")

        names = [each.name for each in self.household.view().categories]

        self.assertEqual(
            names,
            ["Wohnen", "Lebensmittel", "Mobilität", "Freizeit", "Sonstiges"],
        )


if __name__ == "__main__":
    unittest.main()

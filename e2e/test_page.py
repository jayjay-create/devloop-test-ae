"""One flow through the page in a real browser.

It needs Playwright, so it lives outside what the system python3 discovers:
.venv/bin/python -B -m unittest e2e/test_page.py
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

PROJECT = Path(__file__).parent.parent

# Amounts of seven digits, spent and received. With the sample files December
# adds up to 9.999.999, which is about as wide as such a number gets.
LARGE = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung\r\n"
    "02.12.2026;02.12.2026;Beispielbank;Lastschrift;Kauf;-9.997.456,00;EUR\r\n"
    # A purpose without blanks that is longer than a line has to break inside.
    f"02.12.2026;02.12.2026;Beispielshop;Lastschrift;{'X' * 60};-85,00;EUR\r\n"
    "02.12.2026;02.12.2026;Haftpflichtversicherung AG;Lastschrift;Beitrag;-1.234,50;EUR\r\n"
    # Words that are wider than a card with its full padding leaves them.
    "04.12.2026;04.12.2026;Wohnungsbaugenossenschaft;Lastschrift;Miete;-1,00;EUR\r\n"
    "04.12.2026;04.12.2026;Rechtsschutzversicherung;Lastschrift;Beitrag;-1,00;EUR\r\n"
    "04.12.2026;04.12.2026;Lebensversicherungsverein;Lastschrift;Beitrag;-1,00;EUR\r\n"
    "03.12.2026;03.12.2026;Erika Muster;Gutschrift;Erlös;9.998.995,30;EUR\r\n"
)

OLD = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung\r\n"
    "02.01.2001;02.01.2001;Hausverwaltung Beispiel;Lastschrift;Miete;-850,00;EUR\r\n"
    "07.01.2001;07.01.2001;Beispielmarkt GmbH;Lastschrift;Einkauf;-51,20;EUR\r\n"
)

# The texts that lie on more than one line: every word of the headings and
# sentences, and each amount and month label as a whole.
BROKEN = """() => {
  const broken = [];
  const check = (selector, whole) => {
    for (const element of document.querySelectorAll(selector)) {
      const node = element.firstChild;
      const text = node.textContent;
      const parts = whole ? [[0, text.length]] : [...text.matchAll(/\\S+/g)]
        .map(match => [match.index, match.index + match[0].length]);
      for (const [start, end] of parts) {
        const range = document.createRange();
        range.setStart(node, start);
        range.setEnd(node, end);
        if (range.getClientRects().length !== 1) broken.push(text);
      }
    }
  };
  check("header b, h2, h3, summary, .hero p, .quiet, li > span:first-child", false);
  check(".row .state, .of", false);
  check(".ask b > span:last-child, .why, button, label, .doubt", false);
  check(".big, .sum, li > span:nth-child(2), .amount, nav a, nav span", true);
  return broken;
}"""


class PageTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        shutil.copytree(PROJECT / "beispiele", temporary.name, dirs_exist_ok=True)
        self.folder = Path(temporary.name)
        self.server, self.url = self.serve("0")

    def serve(self, port):
        """A started program and the address it prints."""
        server = subprocess.Popen(  # noqa: S603 - our own program
            [sys.executable, "-B", "-m", "unsergeld", self.folder, "--port", port],
            stdout=subprocess.PIPE,
            encoding="utf-8",
            cwd=PROJECT,
        )
        self.addCleanup(server.communicate)
        self.addCleanup(server.terminate)
        return server, server.stdout.readline().strip()

    def test_the_page_shows_the_figures_of_the_sample_files(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            complaints = []
            page.on("console", lambda message: complaints.append(message.text))

            page.goto(self.url + "?monat=2026-12")

            expect(page.locator(".big")).to_have_text("1.221 €")
            expect(page.get_by_text("gibt es keine")).to_have_count(0)
            expect(page.get_by_text("unvollständig")).to_have_count(0)
            booking = page.get_by_text("Hausverwaltung Beispiel")
            expect(booking).to_be_hidden()
            page.get_by_text("8 Buchungen").click()
            expect(booking).to_be_visible()

            page.get_by_role("link", name="‹ November 2026").click()

            expect(page.locator(".big")).to_have_text("922 €")
            self.assertEqual(complaints, [])
            browser.close()

    def test_an_own_iban_is_entered_and_a_doubtful_booking_confirmed(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            complaints = []
            page.on("console", lambda message: complaints.append(message.text))
            page.goto(self.url + "?monat=2026-12")
            expect(page.locator(".big")).to_have_text("1.221 €")

            page.get_by_text("Einstellungen").click()
            page.get_by_label("Eigene IBANs").fill("DE00 0000 0000 0000 0000 00")
            page.get_by_role("button", name="Speichern").click()

            expect(page.locator(".big")).to_have_text("1.021 €")
            cards = page.locator(".ask")
            expect(cards).to_have_count(2)

            cards.first.get_by_role("button", name="Echt, zählt").click()

            expect(cards).to_have_count(1)
            expect(page.locator(".big")).to_have_text("1.021 €")
            self.assertEqual(page.url, self.url + "?monat=2026-12")
            self.assertEqual(complaints, [])
            browser.close()

    def test_a_category_is_changed_and_the_sums_move(self):
        # A month long past, so that it is never the one the page opens on.
        (self.folder / "alt.csv").write_bytes(OLD.encode("cp1252"))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            complaints = []
            page.on("console", lambda message: complaints.append(message.text))
            page.goto(self.url + "?monat=2001-01")
            sums = page.locator(".row .sum")
            expect(sums).to_have_text(["901 €"])

            page.get_by_text("2 Buchungen").click()
            choice = page.get_by_label("Kategorie für Hausverwaltung Beispiel")
            choice.select_option("Wohnen")
            entry = page.locator("li").filter(has=choice)
            entry.get_by_role("button", name="Übernehmen").click()

            expect(page.locator(".row h3")).to_have_text(["Wohnen", "Sonstiges"])
            expect(sums).to_have_text(["850 €", "51 €"])
            expect(page.locator(".big")).to_have_text("901 €")
            self.assertEqual(page.url, self.url + "?monat=2001-01")
            self.assertEqual(complaints, [])
            browser.close()

    def test_a_budget_below_the_spending_is_warned_about_in_words(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            complaints = []
            page.on("console", lambda message: complaints.append(message.text))
            page.goto(self.url + "?monat=2026-11")
            expect(page.get_by_text("über dem Budget")).to_have_count(0)

            page.get_by_text("Einstellungen").click()
            field = page.get_by_label("Budget Sonstiges in Euro")
            field.fill("900")
            field.press("Enter")

            # "ist" or "war", as the month lies to the day of the run.
            expect(page.locator(".hero .state")).to_have_text(
                re.compile(r"^Sonstiges (ist|war) über dem Budget\.$")
            )
            expect(page.locator(".row .state")).to_have_text("▲ 22 € über Budget")
            expect(page.locator(".big")).to_have_text("22 €")
            self.assertEqual(page.url, self.url + "?monat=2026-11")
            # The policy of the page must not stop the width or the colour.
            row = page.locator(".row").bounding_box()
            bar = page.locator(".bar i").bounding_box()
            self.assertEqual(bar["width"], row["width"])
            expect(page.locator(".bar i")).to_have_css(
                "background-color", "rgb(176, 57, 31)"
            )
            self.assertEqual(complaints, [])

            # November spends 922 euros: over, nearly used up, in order.
            for budget, words, sentence, colour in (
                ("900", "▲ 22 € über Budget", "über dem Budget", "176, 57, 31"),
                ("1000", "● fast aufgebraucht", "knapp", "169, 106, 15"),
                ("2000", "✓ in Ordnung", "alles in Ordnung", "86, 112, 63"),
            ):
                with self.subTest(budget=budget):
                    if not field.is_visible():
                        page.get_by_text("Einstellungen").click()
                    field.fill(budget)
                    field.press("Enter")
                    for selector, text in (
                        (".row .state", words),
                        (".hero .state", sentence),
                    ):
                        said = page.locator(selector)
                        expect(said).to_contain_text(text)
                        expect(said).to_have_css("color", f"rgb({colour})")
            browser.close()

    def test_several_budgets_are_saved_by_one_click_or_by_enter(self):
        typed = {"Wohnen": "900,00", "Freizeit": "50,00", "Sonstiges": "1.200,50"}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for way in ("click", "enter"):
                with self.subTest(way=way):
                    (self.folder / "unser-geld.json").unlink(missing_ok=True)
                    page = browser.new_page()
                    page.goto(self.url + "?monat=2026-11")
                    page.get_by_text("Einstellungen").click()
                    fields = {
                        name: page.get_by_label(f"Budget {name} in Euro")
                        for name in typed
                    }
                    for name, amount in typed.items():
                        fields[name].fill(amount)

                    with page.expect_navigation():
                        if way == "click":
                            page.get_by_role("button", name="Speichern").click()
                        else:
                            fields["Freizeit"].press("Enter")

                    # Afresh: a refused page would show the typed values, too.
                    page.goto(self.url + "?monat=2026-11")
                    page.get_by_text("Einstellungen").click()
                    for name, amount in typed.items():
                        expect(fields[name]).to_have_value(amount)
                    page.close()
            browser.close()

    def test_a_page_from_before_a_restart_says_so_and_the_next_click_saves(self):
        typed = {"Wohnen": "900,00", "Freizeit": "50,00"}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.goto(self.url + "?monat=2026-11")
            page.get_by_text("Einstellungen").click()
            fields = {
                name: page.get_by_label(f"Budget {name} in Euro") for name in typed
            }
            for name, amount in typed.items():
                fields[name].fill(amount)
            self.server.terminate()
            self.server.wait()
            port = str(urlsplit(self.url).port)
            self.assertEqual(self.serve(port)[1], self.url)
            save = page.get_by_role("button", name="Speichern")
            note = page.get_by_text(
                "Das Programm wurde inzwischen neu gestartet. "
                "Es ist noch nichts gespeichert, bitte klick noch einmal."
            )

            with page.expect_navigation():
                save.click()

            expect(note).to_be_visible()
            for name, amount in typed.items():
                expect(fields[name]).to_have_value(amount)
            self.assertFalse((self.folder / "unser-geld.json").exists())

            # A reload sends the old form again and must not leave one stuck.
            page.reload()

            expect(note).to_be_visible()
            with page.expect_navigation():
                save.click()

            expect(note).to_have_count(0)
            # Afresh: a refused page would show the typed values, too.
            page.goto(self.url + "?monat=2026-11")
            page.get_by_text("Einstellungen").click()
            for name, amount in typed.items():
                expect(fields[name]).to_have_value(amount)
            browser.close()

    def test_nothing_breaks_apart_or_scrolls_sideways_at_320_pixels(self):
        (self.folder / "gross.csv").write_bytes(LARGE.encode("cp1252"))
        # So that the page also holds cards of both kinds and a booking not counted.
        (self.folder / "unser-geld.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "rules": [
                        {"type": "word", "match": match, "category": category}
                        for match, category in (
                            ("Hausverwaltung Beispiel", "Wohnen"),
                            ("Beispielmarkt GmbH", "Lebensmittel"),
                        )
                    ],
                    # In December over, nearly used up and in order; in November
                    # nothing is over. One budget has seven digits.
                    "budgets": {
                        "Wohnen": "1000.00",
                        "Lebensmittel": "9999999.00",
                        "Freizeit": "50.50",
                        "Sonstiges": "30.00",
                    },
                    "decisions": [],
                    "own": {
                        "ibans": ["DE00000000000000000000"],
                        "names": [
                            "Haftpflichtversicherung AG",
                            "Wohnungsbaugenossenschaft",
                            "Rechtsschutzversicherung",
                            "Lebensversicherungsverein",
                        ],
                    },
                }
            ),
            encoding="utf-8",
        )
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 320, "height": 800})
            words = {
                "over": re.compile(r"^▲ .* über Budget$"),
                "warning": "● fast aufgebraucht",
                "ok": "✓ in Ordnung",
            }
            shown = {
                "2026-12": {"over": 1, "warning": 1, "ok": 2},
                "2026-11": {"over": 0, "warning": 1, "ok": 3},
                "2026-09": {},
            }
            # The serif differs between systems. Courier stands for a wide one.
            for font in (None, "Courier New,monospace"):
                for month in ("2026-12", "2026-11", "2026-09"):
                    with self.subTest(month=month, font=font):
                        page.goto(f"{self.url}?monat={month}")
                        if font:
                            page.add_style_tag(content=f":root{{--serif:{font}}}")
                        for summary in page.locator("summary").all():
                            summary.click()

                        for state, count in shown[month].items():
                            said = page.locator(f".row.{state} .state")
                            expect(said).to_have_text([words[state]] * count)
                        if month == "2026-11":
                            expect(page.locator(".hero.warning .state")).to_have_text(
                                re.compile(r"^Wohnen (wird|wurde) knapp\.$")
                            )
                        expect(page.locator(".ask")).to_have_count(6)
                        not_counted = 2 if month == "2026-12" else 0
                        left_out = page.locator('li form[action="/confirm"]')
                        expect(left_out).to_have_count(not_counted)
                        self.assertEqual(page.evaluate(BROKEN), [])
                        width = page.evaluate("document.documentElement.scrollWidth")
                        self.assertEqual(width, 320)
            browser.close()

    def test_the_month_label_reaches_the_right_edge(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            # No month is later than this one, so no link follows the label.
            page.goto(self.url + "?monat=9999-12")

            label = page.locator("nav span").bounding_box()
            header = page.locator("header").bounding_box()
            self.assertEqual(label["x"] + label["width"], header["x"] + header["width"])
            browser.close()


if __name__ == "__main__":
    unittest.main()

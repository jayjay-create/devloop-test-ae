import html
import http.client
import json
import re
import socket
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from unsergeld.app import Household
from unsergeld.model import INCOME
from unsergeld.store import Store
from unsergeld.web.server import create_server

HEADER = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung"
)
TODAY = date(2026, 12, 23)
CATEGORIES = ("Wohnen", "Lebensmittel", "Mobilität", "Freizeit", "Sonstiges")
RESTARTED = (
    "Das Programm wurde inzwischen neu gestartet. "
    "Es ist noch nichts gespeichert, bitte klick noch einmal."
)
# The settings form with nothing typed into it: each field and what it showed.
FIELDS = (*(f"budget-{name}" for name in CATEGORIES), "ibans", "names")
BLANK = dict.fromkeys([*FIELDS, *(f"shown-{name}" for name in FIELDS)], "")


def row(day, amount, counterparty="Beispielladen", purpose="Einkauf"):
    return f"{day};{day};{counterparty};Lastschrift;{purpose};{amount};EUR"


class ServerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.today = TODAY
        household = Household(
            self.folder,
            Store(self.folder / "unser-geld.json"),
            today=lambda: self.today,
        )
        self.sorted_tokens = set()
        server = create_server(household, 0, today=lambda: self.today)
        self.address, self.port = server.server_address[:2]
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def write(self, name, *rows):
        content = "".join(line + "\r\n" for line in (HEADER, *rows))
        (self.folder / name).write_bytes(content.encode("cp1252"))

    def request(self, path="/", method="GET", hosts=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest(method, path, skip_host=True)
        for host in [f"127.0.0.1:{self.port}"] if hosts is None else hosts:
            connection.putheader("Host", host)
        connection.endheaders()
        response = connection.getresponse()
        return response, response.read().decode("utf-8")

    def page(self, path="/", status=200):
        response, body = self.request(path)
        self.assertEqual(response.status, status)
        return body

    def test_it_listens_on_this_computer_only(self):
        self.assertEqual(self.address, "127.0.0.1")

    def test_the_page_shows_the_spending_of_the_current_month(self):
        self.write(
            "a.csv",
            row("02.12.2026", "-1.234,50", "Beispiel Wohnen", "Miete"),
            row("03.12.2026", "2.000,00", "Erika Muster", "Gehalt"),
        )

        page = self.page()

        self.assertIn('<div class="big" style="--chars:7">1.235 €</div>', page)
        self.assertIn("Dezember 2026", page)
        self.assertEqual(
            re.findall(r'<h3>(.*?)</h3><span class="sum">(.*?)</span>', page),
            [("Sonstiges", "1.235 €")],
        )
        quiet = "Ohne Buchungen: Wohnen, Lebensmittel, Mobilität, Freizeit"
        self.assertIn(f'<p class="quiet">{quiet}</p>', page)
        self.assertLess(page.index("Sonstiges"), page.index(quiet))
        details = page[page.index("Sonstiges") :]
        for text in ("<details>", "02.12.", "Beispiel Wohnen", "Miete"):
            self.assertIn(text, details)
        self.assertIn("<span>1.234,50 €</span>", details)
        income = page[page.index("Einnahmen") :]
        self.assertIn("Erika Muster", income)
        self.assertIn("<span>2.000,00 €</span>", income)

    def test_an_earlier_month_is_chosen_by_link(self):
        self.write("a.csv", row("02.10.2026", "-3,00"), row("02.12.2026", "-5,00"))

        self.assertIn('href="/?monat=2026-11"', self.page())
        october = self.page("/?monat=2026-10")
        self.assertIn('<div class="big">3 €</div>', october)
        self.assertIn('href="/?monat=2026-11"', october)
        self.assertNotIn('href="/?monat=2026-09"', october)

    def test_a_month_without_bookings_says_so(self):
        self.write("a.csv", row("02.12.2026", "-5,00"))

        page = self.page("/?monat=2026-11")

        self.assertIn("Im November 2026 gibt es keine Buchungen.", page)
        self.assertNotIn('class="big"', page)

    def test_an_unreadable_file_is_named_and_the_sums_called_incomplete(self):
        self.write("gut.csv", row("02.12.2026", "-5,00"))
        self.assertNotIn("unvollständig", self.page())
        self.write("kaputt.csv", row("02.12.2026", "x"))

        page = self.page()

        self.assertIn("Die Summen sind unvollständig.", page)
        self.assertIn("kaputt.csv", page)
        self.assertIn("Zeile 2: Betrag ungültig", page)

    def test_a_month_that_is_none_renders_the_page_with_a_message(self):
        for month in ("2026-13", "0000-01", "12-2026", "", "2026-12&monat=2026-11"):
            with self.subTest(month=month):
                page = self.page(f"/?monat={month}", status=400)

                self.assertIn("Ungültiger Monat", page)
                self.assertIn("Unser Geld", page)

    def test_markup_from_a_statement_is_shown_escaped(self):
        markup = "<b onclick='x'>&"
        self.write(
            "a.csv",
            row("02.12.2026", "-1,00", markup, "<i>"),
            row("03.12.2026", "1,00", "<u>"),
        )
        self.write("<s>.csv", "x")

        page = self.page()

        self.assertIn("&lt;b onclick=&#x27;x&#x27;&gt;&amp;", page)
        for raw in ("<b onclick", "<i>", "<u>", "<s>"):
            self.assertNotIn(raw, page)

    def test_a_foreign_host_is_refused(self):
        self.write("a.csv", row("02.12.2026", "-1,00", "Geheim"))
        own = f"127.0.0.1:{self.port}"
        for hosts in (
            ["example.org"],
            [f"example.org:{self.port}"],
            ["127.0.0.1"],
            [f"127.0.0.1:{self.port + 1}"],
            [own, "example.org"],
            [],
        ):
            for method in ("GET", "POST"):
                with self.subTest(hosts=hosts, method=method):
                    response, body = self.request(method=method, hosts=hosts)

                    self.assertEqual(response.status, 403)
                    self.assertIn("Anfrage abgelehnt", body)
                    self.assertNotIn("Geheim", body)

    def test_localhost_is_an_own_host(self):
        response, _ = self.request(hosts=[f"localhost:{self.port}"])

        self.assertEqual(response.status, 200)

    def test_a_request_without_a_version_is_refused(self):
        self.write("a.csv", row("02.12.2026", "-1,00", "Geheim"))

        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as client:
            client.sendall(b"GET /\r\n\r\n")
            answer = b"".join(iter(lambda: client.recv(65536), b"")).decode("utf-8")

        self.assertIn("Anfrage abgelehnt", answer)
        self.assertNotIn("Geheim", answer)

    def test_other_paths_and_methods_are_refused_in_german(self):
        for method, path, status, message in (
            ("GET", "/fremd", 404, "Seite nicht gefunden"),
            ("PUT", "/", 501, "Anfrage abgelehnt"),
        ):
            with self.subTest(method=method, path=path):
                response, body = self.request(path, method)

                self.assertEqual(response.status, status)
                self.assertIn(message, body)

    def test_a_form_of_this_start_to_another_path_is_refused_in_german(self):
        for path in ("/", "/budget", "/own"):
            with self.subTest(path=path):
                response, body = self.post(path, {"csrf": self.csrf()})

                self.assertEqual(response.status, 404)
                self.assertIn("Seite nicht gefunden", body)

    def test_every_answer_carries_the_security_headers(self):
        for path in ("/", "/fremd"):
            with self.subTest(path=path):
                response, _ = self.request(path)

                self.assertEqual(
                    response.headers["Content-Security-Policy"],
                    "default-src 'none'; style-src 'unsafe-inline'; "
                    "form-action 'self'; frame-ancestors 'none'",
                )
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
                self.assertEqual(
                    response.headers["Content-Type"], "text/html; charset=utf-8"
                )

    def test_a_folder_that_is_gone_is_reported_in_german(self):
        self.folder.rmdir()
        self.addCleanup(self.folder.mkdir)

        page = self.page(status=500)

        self.assertIn("Der Ordner kann nicht gelesen werden", page)

    def post(self, path, fields, origin=None, length=None, host=None):
        """origin and length: None for the right one, "" for no header."""
        body = urlencode(fields).encode("ascii")
        host = host or f"127.0.0.1:{self.port}"
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest("POST", path, skip_host=True)
        headers = {
            "Host": host,
            "Origin": f"http://{host}" if origin is None else origin,
            "Content-Length": str(len(body)) if length is None else length,
        }
        for name, value in headers.items():
            if value:
                connection.putheader(name, value)
        connection.endheaders(body if length is None else None)
        response = connection.getresponse()
        return response, response.read().decode("utf-8")

    def csrf(self, page=None):
        """The token in the page, without one in a freshly loaded page."""
        match = re.search(r'name="csrf" value="([^"]+)"', page or self.page())
        return match[1] if match else ""

    def data(self):
        path = self.folder / "unser-geld.json"
        return path.read_bytes() if path.exists() else None

    def shown(self, page):
        """What a browser would send of the settings form, nothing typed."""
        fields = re.findall(r'<input name="(budget-[^"]+)"[^>]* value="([^"]*)"', page)
        areas = re.findall(
            r'<textarea name="(\w+)"[^>]*>\n(.*?)</textarea>', page, re.DOTALL
        )
        hidden = re.findall(
            r'<input type="hidden" name="(shown-[^"]+)" value="([^"]*)"', page
        )
        found = [*fields, *areas, *hidden]
        return {name: html.unescape(value) for name, value in found}

    def settings(self, changes):
        """The settings form as the page shows it, with the changes typed into it."""
        return {**BLANK, **self.shown(self.page()), "csrf": self.csrf(), **changes}

    def save(self, changes, **request):
        return self.post("/settings", self.settings(changes), **request)

    def card_token(self, card=0):
        tokens = re.findall(r'name="token" value="([0-9a-f]{64})"', self.page())
        return tokens[2 * card] if len(tokens) > 2 * card else ""

    def doubtful(self):
        """Two bookings that wait to be confirmed."""
        self.write(
            "a.csv",
            row("02.12.2026", "-8,40", "Bäckerei Beispiel", "Brot"),
            row("02.12.2026", "-8,40", "Bäckerei Beispiel", "Kuchen"),
        )

    def answers(self):
        """Where each button of the cards leads, in the order they stand in."""
        cards = self.page().split('<article class="ask">')[1:]
        form = r'action="(/[a-z]+)".*?<button>(.*?)</button>'
        return [re.findall(form, card.partition("</article>")[0]) for card in cards]

    def test_a_card_asks_about_each_doubtful_booking(self):
        self.doubtful()

        page = self.page()

        self.assertIn("<h2>Bitte kurz bestätigen</h2>", page)
        self.assertLess(page.index('class="categories"'), page.index("Bitte kurz"))
        self.assertEqual(page.count('class="ask"'), 2)
        self.assertEqual(page.count("8,40 €</span> <span>an Bäckerei Beispiel"), 2)
        self.assertIn(
            "02.12. „Brot“: ein zweites Mal mit anderem Zweck. Doppelt?", page
        )
        similar = [("/confirm", "Echt, zählt"), ("/exclude", "Doppelt, zählt nicht")]
        self.assertEqual(self.answers(), [similar] * 2)
        self.assertEqual(page.count("● bitte bestätigen"), 2)

    def test_a_card_about_a_transfer_words_both_answers(self):
        self.write("a.csv", row("18.11.2026", "-300,00", "Alex Muster", "Geld"))
        self.write("b.csv", row("19.11.2026", "20,00", "Alex Muster", "Zurück"))
        self.save({"names": "Alex Muster"})

        page = self.page()

        self.assertIn("300,00 €</span> <span>an Alex Muster", page)
        self.assertIn("20,00 €</span> <span>von Alex Muster", page)
        self.assertIn("18.11. „Geld“: Ist das Geld zwischen euren Konten?", page)
        transfer = ("/exclude", "Ja, Umbuchung")
        self.assertEqual(
            self.answers(),
            [
                [transfer, ("/confirm", "Nein, Einnahme")],
                [transfer, ("/confirm", "Nein, Ausgabe")],
            ],
        )

    def test_a_card_with_both_doubts_asks_both(self):
        self.write(
            "a.csv",
            row("18.11.2025", "-3,00", "Alex Muster", "eins"),
            row("18.11.2025", "-3,00", "Alex Muster", ""),
        )
        self.save({"names": "Alex Muster"})

        page = self.page()

        question = "Zwischen euren Konten oder doppelt gebucht?"
        self.assertIn(f"18.11.2025 „eins“: {question}", page)
        self.assertIn(f"18.11.2025: {question}", page)
        both = [("/confirm", "Zählt"), ("/exclude", "Zählt nicht")]
        self.assertEqual(self.answers(), [both] * 2)

    def test_without_a_doubt_nothing_is_asked(self):
        self.write("a.csv", row("02.12.2026", "-1,00"))

        page = self.page()

        self.assertNotIn("Bitte kurz", page)
        self.assertNotIn("bestätigen", page)
        self.assertNotIn("Nicht gezählt", page)

    def test_a_doubtful_booking_is_confirmed(self):
        self.doubtful()
        form = {"csrf": self.csrf(), "token": self.card_token(), "monat": "2026-12"}

        response, _ = self.post("/confirm", form)

        self.assertEqual(response.status, 303)
        self.assertEqual(response.headers["Location"], "/?monat=2026-12")
        self.assertEqual(self.page().count('class="ask"'), 1)

    def test_an_excluded_booking_is_listed_and_taken_back(self):
        self.doubtful()
        csrf = self.csrf()
        token = self.card_token()

        self.post("/exclude", {"csrf": csrf, "token": token})

        page = self.page()
        self.assertIn('<div class="big">8 €</div>', page)
        left = page[page.index("Nicht gezählt (1)") :]
        self.assertIn("ausgeschlossen", left)
        self.assertIn("-8,40 €", left)
        self.assertIn('action="/confirm"', left)
        self.assertIn(token, left)
        self.assertIn(">Doch mitzählen</button>", left)

        self.post("/confirm", {"csrf": csrf, "token": token})

        page = self.page()
        self.assertIn('<div class="big">17 €</div>', page)
        self.assertNotIn("Nicht gezählt", page)

    def test_a_refused_form_comes_back_with_everything_typed(self):
        self.set_budget("Sonstiges", "70")
        ibans = "DE00 0000 0000 0000 0000 00\r\nDE11 1111"
        names = "Erika Muster\r\n</textarea><b>"
        budgets = {
            "Wohnen": "900",
            "Lebensmittel": '"<b>',
            "Mobilität": "1.234,5",
            "Freizeit": "-5",
            "Sonstiges": "",
        }
        typed = {f"budget-{name}": text for name, text in budgets.items()}

        response, body = self.save({**typed, "ibans": ibans, "names": names})

        self.assertEqual(response.status, 400)
        self.assertEqual(
            self.budget_fields(body),
            {name: html.escape(text) for name, text in budgets.items()},
        )
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        self.assertIn(f">\n{ibans}</textarea>", body)
        self.assertIn(">\nErika Muster\r\n&lt;/textarea&gt;&lt;b&gt;</textarea>", body)
        self.assertNotIn(" open>", self.page())

    def test_every_text_of_a_statement_on_a_card_and_left_out_is_escaped(self):
        name = "<b name>"
        self.write(
            "a.csv",
            row("02.12.2026", "-1,00", name, "<i eins>"),
            row("03.12.2026", "-2,00", name, "<i zwei>"),
        )
        csrf = self.csrf()
        self.save({"names": name})
        self.post("/exclude", {"csrf": csrf, "token": self.card_token()})

        page = self.page()

        card = page[page.index('<article class="ask">') :].partition("</article>")[0]
        left = page[page.index("Nicht gezählt (1)") :].partition("</ul>")[0]
        for place, part, purpose in (
            ("card", card, "&lt;i eins&gt;"),
            ("not counted", left, "&lt;i zwei&gt;"),
        ):
            with self.subTest(place=place, text="counterparty"):
                self.assertIn("&lt;b name&gt;", part)
                self.assertNotIn(name, part)
            with self.subTest(place=place, text="purpose"):
                self.assertIn(purpose, part)
                self.assertNotIn("<i ", part)

    def test_the_settings_show_what_is_stored(self):
        names = "Erika Muster\r\n</textarea><b>"
        response, _ = self.save(
            {"ibans": "de00 0000 0000 0000 0000 00", "names": names}
        )

        self.assertEqual(response.status, 303)
        self.assertEqual(response.headers["Location"], "/")
        page = self.page()
        settings = page[page.index("<summary>Einstellungen</summary>") :]
        self.assertIn(">\nDE00000000000000000000</textarea>", settings)
        self.assertIn(
            ">\nErika Muster\n&lt;/textarea&gt;&lt;b&gt;</textarea>", settings
        )

    def test_a_change_is_taken_from_localhost_too(self):
        response, _ = self.save(
            {"names": "Erika Muster"}, host=f"localhost:{self.port}"
        )

        self.assertEqual(response.status, 303)
        self.assertIsNotNone(self.data())

    def test_only_a_month_is_followed_back(self):
        for month in ("2026-13", "//example.org", "2026-12\r\nX: y"):
            with self.subTest(month=month):
                response, _ = self.save({"monat": month})

                self.assertEqual(response.headers["Location"], "/")

    def assert_refused(self, status, fields, says="Anfrage abgelehnt", **request):
        self.doubtful()
        for path in ("/confirm", "/exclude", "/categorise", "/settings"):
            with self.subTest(path=path, **request):
                form = {
                    "token": self.card_token(),
                    "category": "Freizeit",
                    **BLANK,
                    "budget-Freizeit": "1",
                    "names": "Fremd",
                    **fields,
                }

                response, body = self.post(path, form, **request)

                self.assertEqual(response.status, status)
                self.assertIn(says, body)
                self.assertIsNone(self.data())

    def test_a_post_with_a_foreign_origin_changes_nothing(self):
        for origin in (
            "",
            "null",
            "http://example.org",
            f"https://127.0.0.1:{self.port}",
            f"http://127.0.0.1:{self.port + 1}",
            f"http://localhost:{self.port}",
        ):
            with self.subTest(origin=origin):
                self.assert_refused(403, {"csrf": self.csrf()}, origin=origin)

    def test_a_post_without_the_token_changes_nothing_and_says_why(self):
        for fields in ({}, {"csrf": ""}, {"csrf": "falsch"}, {"csrf": "ä"}):
            with self.subTest(fields=fields):
                self.assert_refused(403, fields, says=RESTARTED)

    def test_a_foreign_origin_gets_no_note_about_a_new_start(self):
        for path in ("/settings", "/budget", "/fremd"):
            with self.subTest(path=path):
                form = {**BLANK, "csrf": "alt", "budget-Wohnen": "1"}

                response, body = self.post(path, form, origin="http://example.org")

                self.assertEqual(response.status, 403)
                self.assertIn("Anfrage abgelehnt", body)
                self.assertNotIn(RESTARTED, body)
                self.assertIsNone(self.data())

    def from_an_earlier_start(self, changes):
        """The settings form of a page that does not know this start's token."""
        return {**self.settings(changes), "csrf": "alt"}

    def test_the_note_keeps_what_was_typed_into_the_settings(self):
        ibans = "DE00 0000 0000 0000 0000 00\r\nDE11 1111"
        budgets = dict.fromkeys(CATEGORIES, "") | {"Wohnen": '"<b>', "Freizeit": "50"}
        typed = {f"budget-{name}": text for name, text in budgets.items()}
        form = self.from_an_earlier_start({**typed, "ibans": ibans, "names": "Erika"})

        response, body = self.post("/settings", form)

        self.assertEqual(response.status, 403)
        self.assertIn(RESTARTED, body)
        self.assertEqual(
            self.budget_fields(body),
            {name: html.escape(text) for name, text in budgets.items()},
        )
        self.assertIn(f">\n{ibans}</textarea>", body)
        self.assertIn(">\nErika</textarea>", body)
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        self.assertIsNone(self.data())

    def test_the_note_stands_on_the_page_of_the_forms_month(self):
        self.write("a.csv", row("02.11.2026", "-5,00"))
        form = self.from_an_earlier_start({"monat": "2026-11"})

        _, body = self.post("/settings", form)

        self.assertIn("<span>November 2026</span>", body)

    def test_after_the_note_only_what_was_changed_on_the_old_page_is_saved(self):
        iban, other = "DE00000000000000000000", "DE11111111111111111111"
        self.save({"budget-Wohnen": "900", "ibans": iban, "names": "Erika"})
        older = self.from_an_earlier_start({"budget-Freizeit": "50"})
        # Another page saves what the old one does not touch.
        self.save({"budget-Wohnen": "1", "ibans": other, "names": "Alex"})
        _, body = self.post("/settings", older)

        # What the old page sent, also where it is no longer what is stored.
        shown = self.shown(body)
        self.assertEqual(
            (shown["budget-Wohnen"], shown["ibans"].strip(), shown["names"].strip()),
            ("900,00", iban, "Erika"),
        )
        response, _ = self.post(
            "/settings", {**self.shown(body), "csrf": self.csrf(body)}
        )

        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.stored(), ({"Wohnen": "1", "Freizeit": "50"}, [other], ["Alex"])
        )

    def test_the_note_keeps_the_chosen_category_and_its_list_unfolded(self):
        self.write(
            "a.csv",
            row("02.12.2026", "-5,00", "Kino", "Karten"),
            row("03.12.2026", "4,00", "Erika Muster", "Anteil"),
        )
        (spending, _, _), (income, _, _) = self.forms(self.page())
        before = {each: said for each, said, _ in self.forms(self.page())}
        for place, token, summary in (
            ("category", spending, "<details open><summary>1 Buchung</summary>"),
            ("income", income, '<details class="more" open><summary>Einnahmen'),
        ):
            with self.subTest(place=place):
                form = {"csrf": "alt", "token": token, "category": "Wohnen"}

                response, body = self.post("/categorise", form)

                self.assertEqual(response.status, 403)
                chosen = {each: said for each, said, _ in self.forms(body)}
                self.assertEqual(chosen, {**before, token: ["Wohnen"]})
                self.assertEqual(body.count(" open>"), 1)
                self.assertIn(summary, body)
                self.assertIsNone(self.data())

        form = {**self.hidden_fields(body), "token": spending, "category": "Wohnen"}
        response, _ = self.post("/categorise", form)

        self.assertEqual(response.status, 303)
        self.assertIn('<h3>Wohnen</h3><span class="sum">5 €</span>', self.page())

    def test_an_answer_button_can_be_pressed_again_after_the_note(self):
        self.doubtful()
        token = self.card_token()
        for path, left_out in (("/exclude", True), ("/confirm", False)):
            with self.subTest(path=path):
                before = self.data()

                response, body = self.post(path, {"csrf": "alt", "token": token})

                self.assertEqual(response.status, 403)
                self.assertIn(RESTARTED, body)
                # "/confirm" is sent for the booking "/exclude" has left out.
                self.assertEqual(" open>" in body, path == "/confirm")
                self.assertEqual(self.data(), before)
                form = {"csrf": self.csrf(body), "token": token}
                response, _ = self.post(path, form)
                self.assertEqual(response.status, 303)
                self.assertEqual("Nicht gezählt (1)" in self.page(), left_out)

    def test_after_the_note_only_a_left_out_booking_unfolds_its_list(self):
        self.write(
            "a.csv",
            row("02.12.2026", "-8,40", "Bäckerei Beispiel", "Brot"),
            row("02.12.2026", "-8,40", "Bäckerei Beispiel", "Kuchen"),
            row("03.12.2026", "-9,00", "Kiosk", "eins"),
            row("03.12.2026", "-9,00", "Kiosk", "zwei"),
        )
        left_out = self.card_token()
        self.post("/exclude", {"csrf": self.csrf(), "token": left_out})
        unfolded = '<details class="more" open><summary>Nicht gezählt (1)'
        for place, token, expected in (
            ("card", self.card_token(), False),
            ("list", left_out, True),
        ):
            with self.subTest(place=place):
                _, body = self.post("/confirm", {"csrf": "alt", "token": token})

                self.assertIn("Nicht gezählt (1)", body)
                self.assertEqual(unfolded in body, expected)
                self.assertEqual(body.count(" open>"), int(expected))

    def test_a_length_that_is_none_is_refused_before_a_foreign_origin(self):
        for length, status in (("", 411), ("x", 411), ("65537", 413)):
            with self.subTest(length=length):
                response, _ = self.post(
                    "/settings", {}, origin="http://example.org", length=length
                )

                self.assertEqual(response.status, status)

    def test_a_setting_sent_emptied_stays_empty_after_the_note(self):
        iban = "DE00 0000 0000 0000 0000 00"
        self.save({"budget-Wohnen": "900", "ibans": iban, "names": "Erika"})
        form = self.from_an_earlier_start(
            {"budget-Wohnen": "", "ibans": "", "names": ""}
        )

        _, body = self.post("/settings", form)

        shown = self.shown(body)
        for field in ("budget-Wohnen", "ibans", "names"):
            with self.subTest(field=field):
                self.assertEqual(shown[field], "")
                self.assertNotEqual(shown[f"shown-{field}"], "")

    def test_an_old_budget_form_sent_emptied_stays_empty(self):
        self.save({"budget-Wohnen": "900"})
        old = {"csrf": "alt", "monat": "2026-12", "category": "Wohnen"}

        _, body = self.post("/budget", {**old, "amount": ""})

        self.assertEqual(self.budget_fields(body)["Wohnen"], "")
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        response, _ = self.post("/settings", {**self.shown(body), "csrf": self.csrf()})
        self.assertEqual(response.status, 303)
        self.assertEqual(self.budgets(), {})

    def test_an_old_budget_form_gets_the_note_and_keeps_the_amount(self):
        self.save({"budget-Wohnen": "900", "names": "Erika"})
        before = self.data()
        # As the page sent it before there was one form for all settings.
        old = {"csrf": "alt", "monat": "2026-12", "category": "Freizeit"}

        response, body = self.post("/budget", {**old, "amount": "1.234,5"})

        self.assertEqual(response.status, 403)
        self.assertIn(RESTARTED, body)
        fields = self.budget_fields(body)
        self.assertEqual((fields["Wohnen"], fields["Freizeit"]), ("900,00", "1.234,5"))
        self.assertIn(">\nErika</textarea>", body)
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        self.assertEqual(self.data(), before)
        response, _ = self.post("/settings", {**self.shown(body), "csrf": self.csrf()})
        self.assertEqual(response.status, 303)
        self.assertEqual(self.budgets(), {"Wohnen": "900", "Freizeit": "1234.5"})

    def test_an_old_form_of_ibans_and_names_gets_the_note_and_keeps_them(self):
        self.save({"budget-Wohnen": "900"})
        before = self.data()
        iban = "DE00 0000 0000 0000 0000 00"
        old = {"csrf": "alt", "monat": "2026-12", "ibans": iban, "names": "Erika"}

        response, body = self.post("/own", old)

        self.assertEqual(response.status, 403)
        self.assertIn(RESTARTED, body)
        self.assertIn(f">\n{iban}</textarea>", body)
        self.assertIn(">\nErika</textarea>", body)
        self.assertEqual(self.budget_fields(body)["Wohnen"], "900,00")
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        self.assertEqual(self.data(), before)
        response, _ = self.post("/settings", {**self.shown(body), "csrf": self.csrf()})
        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.stored(),
            ({"Wohnen": "900"}, ["DE00000000000000000000"], ["Erika"]),
        )

    def test_a_post_of_no_plausible_size_changes_nothing(self):
        for length, status in (("", 411), ("x", 411), ("-1", 411), ("65537", 413)):
            with self.subTest(length=length):
                self.assert_refused(status, {"csrf": self.csrf()}, length=length)

    def test_every_server_has_a_token_of_its_own(self):
        household = Household(
            self.folder, Store(self.folder / "unser-geld.json"), today=lambda: TODAY
        )
        first = self.csrf()
        with create_server(household, 0, today=lambda: TODAY) as server:
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            url = f"http://127.0.0.1:{server.server_address[1]}/"
            with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310
                other = response.read().decode("utf-8")
            thread.join()

        self.assertGreaterEqual(len(first), 32)
        self.assertNotIn(first, other)

    def test_a_booking_that_is_gone_is_reported(self):
        response, body = self.post("/confirm", {"csrf": self.csrf(), "token": "0" * 64})

        self.assertEqual(response.status, 400)
        self.assertIn("Buchung nicht mehr vorhanden", body)
        self.assertIn("Unser Geld", body)

    def test_something_that_is_no_iban_is_reported(self):
        response, body = self.save({"ibans": "<i>"})

        self.assertEqual(response.status, 400)
        self.assertIn("Keine IBAN: &lt;i&gt;", body)
        self.assertIsNone(self.data())

    def test_a_damaged_data_file_is_reported_without_figures(self):
        self.doubtful()
        csrf = self.csrf()
        (self.folder / "unser-geld.json").write_bytes(b"{")

        page = self.page()

        self.assertIn("unser-geld.json ist beschädigt", page)
        for part in ('class="big"', 'class="ask"', "Einstellungen", "<nav", "Bäckerei"):
            self.assertNotIn(part, page)
        response, body = self.save({"csrf": csrf, "names": "Erika"})
        self.assertEqual(response.status, 400)
        self.assertEqual(body.count("unser-geld.json ist beschädigt"), 1)
        self.assertEqual(self.data(), b"{")

    def test_a_change_that_cannot_be_saved_is_reported(self):
        csrf = self.csrf()
        self.folder.chmod(0o500)
        self.addCleanup(self.folder.chmod, 0o700)

        response, body = self.save({"csrf": csrf, "names": "Erika"})

        self.assertEqual(response.status, 500)
        self.assertIn("Die Änderung konnte nicht gespeichert werden", body)

    def set_budget(self, category, amount, **more):
        return self.save({f"budget-{category}": amount, **more})

    def budgets(self):
        return json.loads(self.data() or b"{}").get("budgets", {})

    def budget_fields(self, page):
        """What each budget field holds, by category, as it stands in the page."""
        found = re.findall(r'<input name="budget-([^"]+)"[^>]* value="([^"]*)"', page)
        return dict(found)

    def test_a_budget_is_entered_in_german_and_the_month_is_returned_to(self):
        self.write("a.csv", row("02.11.2026", "-5,00"))
        before = self.page("/?monat=2026-11")
        self.assertEqual(
            self.budget_fields(before),
            dict.fromkeys(CATEGORIES, ""),
        )

        response, _ = self.set_budget("Wohnen", " 1.200,50 ", monat="2026-11")

        self.assertEqual(response.status, 303)
        self.assertEqual(response.headers["Location"], "/?monat=2026-11")
        self.assertEqual(self.budgets(), {"Wohnen": "1200.50"})
        self.assertEqual(self.budget_fields(self.page())["Wohnen"], "1.200,50")

    def test_one_request_stores_every_budget_iban_and_name(self):
        response, _ = self.save(
            {
                "budget-Wohnen": "900",
                "budget-Freizeit": "50,5",
                "budget-Sonstiges": "1.200",
                "ibans": "DE00 0000 0000 0000 0000 00\r\nDE11 1111 1111 1111 1111 11",
                "names": "Erika Muster\r\nAlex Muster",
            }
        )

        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.budgets(), {"Wohnen": "900", "Freizeit": "50.5", "Sonstiges": "1200"}
        )
        self.assertEqual(
            json.loads(self.data())["own"],
            {
                "ibans": ["DE00000000000000000000", "DE11111111111111111111"],
                "names": ["Erika Muster", "Alex Muster"],
            },
        )

    def stored(self):
        data = json.loads(self.data())
        return data["budgets"], data["own"]["ibans"], data["own"]["names"]

    def test_a_save_from_an_older_page_keeps_what_was_saved_meanwhile(self):
        older = self.settings({})
        self.save({"budget-Wohnen": "900", "names": "Erika Muster"})

        response, _ = self.post("/settings", {**older, "budget-Freizeit": "50"})

        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.stored(),
            ({"Wohnen": "900", "Freizeit": "50"}, [], ["Erika Muster"]),
        )

    def test_ibans_and_names_are_kept_each_on_its_own(self):
        iban, other = "DE00000000000000000000", "DE11111111111111111111"
        for changed, typed, meanwhile, kept in (
            ("ibans", iban, {"names": "Erika"}, ([iban], ["Erika"])),
            ("names", "Alex", {"ibans": other}, ([other], ["Alex"])),
        ):
            with self.subTest(changed=changed):
                (self.folder / "unser-geld.json").unlink(missing_ok=True)
                older = self.settings({})
                self.save(meanwhile)

                self.post("/settings", {**older, changed: typed})

                self.assertEqual(self.stored()[1:], kept)

    def test_other_line_breaks_are_no_change(self):
        self.save({"names": "Erika\r\nAlex"})
        for sent, shown in (("\r\n", "\n"), ("\n", "\r\n")):
            with self.subTest(sent=sent, shown=shown):
                older = self.settings({})
                older["names"] = sent.join(["Erika", "Alex"])
                older["shown-names"] = shown.join(["Erika", "Alex"])
                self.save({"names": "Kim"})

                self.post("/settings", older)

                self.assertEqual(self.stored()[2], ["Kim"])
                self.save({"names": "Erika\r\nAlex"})

    def test_a_refused_page_still_keeps_what_was_saved_meanwhile(self):
        older = self.settings({})
        self.save({"budget-Wohnen": "900", "names": "Erika"})
        response, body = self.post("/settings", {**older, "budget-Freizeit": "x"})
        self.assertEqual(response.status, 400)

        fixed = {**self.shown(body), "csrf": self.csrf(), "budget-Freizeit": "50"}
        response, _ = self.post("/settings", fixed)

        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.stored(), ({"Wohnen": "900", "Freizeit": "50"}, [], ["Erika"])
        )

    def test_an_untouched_setting_is_neither_written_nor_checked(self):
        own = {"ibans": ["kaputt"], "names": []}
        data = {"version": 1, "rules": [], "budgets": {"Wohnen": "12.345"}}
        (self.folder / "unser-geld.json").write_text(
            json.dumps({**data, "decisions": [], "own": own}), encoding="utf-8"
        )

        response, _ = self.save({"budget-Freizeit": "50"})

        self.assertEqual(response.status, 303)
        self.assertEqual(
            self.stored(), ({"Wohnen": "12.345", "Freizeit": "50"}, ["kaputt"], [])
        )

    def test_a_request_lacking_a_settings_field_stores_nothing(self):
        filled = {f"budget-{name}": "900" for name in CATEGORIES}
        filled |= {"ibans": "DE00 0000 0000 0000 0000 00", "names": "Erika Muster"}
        self.save(filled)
        before = self.data()
        stored = dict.fromkeys((f"budget-{name}" for name in CATEGORIES), "900,00")
        stored |= {"ibans": "DE00000000000000000000", "names": "Erika Muster"}
        for field in BLANK:
            with self.subTest(field=field):
                # Changed, so that storing the other fields would show.
                form = self.settings(
                    {"budget-Wohnen": "1", "budget-Freizeit": "2", "names": "Alex"}
                )
                del form[field]

                response, body = self.post("/settings", form)

                self.assertEqual(response.status, 400)
                name = field.removeprefix("shown-")
                message = {
                    "ibans": "Die eigenen IBANs fehlen",
                    "names": "Die eigenen Namen fehlen",
                }.get(name, f"Budget {name.removeprefix('budget-')}: Der Betrag fehlt")
                self.assertIn(message, body)
                self.assertEqual(self.data(), before)
                if field == name:
                    self.assertEqual(self.shown(body)[field], stored[field])

    def test_an_empty_budget_takes_it_away(self):
        self.set_budget("Wohnen", "900")
        self.set_budget("Freizeit", "50")

        response, _ = self.set_budget("Wohnen", " ")

        self.assertEqual(response.status, 303)
        self.assertEqual(self.budgets(), {"Freizeit": "50"})

    def test_one_invalid_field_leaves_the_data_file_unchanged(self):
        self.save({"budget-Wohnen": "900", "names": "Erika Muster"})
        before = self.data()
        for field, typed, message in (
            ("budget-Freizeit", "12 Euro", "Budget Freizeit: Kein Betrag: 12 Euro"),
            ("budget-Freizeit", "-5", "Budget Freizeit: Ein Budget kann nicht negativ"),
            ("ibans", "DE11 1111", "Keine IBAN: DE11 1111"),
        ):
            with self.subTest(typed=typed):
                # Valid changes before and behind the invalid field.
                response, body = self.save(
                    {"budget-Wohnen": "1", "names": "Alex", field: typed}
                )

                self.assertEqual(response.status, 400)
                self.assertIn(message, body)
                self.assertEqual(self.data(), before)

    def test_the_first_invalid_field_of_the_page_is_named(self):
        for first, second, message in (
            ("-5", "x", "Budget Wohnen: Ein Budget kann nicht negativ sein"),
            ("x", "-5", "Budget Wohnen: Kein Betrag: x"),
        ):
            with self.subTest(first=first, second=second):
                _, body = self.save(
                    {
                        "budget-Wohnen": first,
                        "budget-Lebensmittel": second,
                        "ibans": "falsch",
                    }
                )

                self.assertIn(message, body)
                self.assertNotIn("Budget Lebensmittel:", body)
                self.assertNotIn("Keine IBAN", body)

    def test_a_refused_budget_comes_back_as_typed_and_changes_nothing(self):
        self.write("a.csv", row("02.11.2026", "-5,00"))
        self.set_budget("Freizeit", "50")
        before = self.data()
        for typed, message in (
            ("1200.50", "Kein Betrag: 1200.50"),
            ("12 Euro", "Kein Betrag: 12 Euro"),
            ('"<b>', "Kein Betrag: &quot;&lt;b&gt;"),
            ("1,234", "Kein Betrag: 1,234"),
            ("-5", "Ein Budget kann nicht negativ sein"),
        ):
            with self.subTest(typed=typed):
                response, body = self.set_budget("Wohnen", typed, monat="2026-11")

                self.assertEqual(response.status, 400)
                self.assertIn(f"Budget Wohnen: {message}", body)
                escaped = html.escape(typed)
                fields = self.budget_fields(body)
                self.assertEqual(
                    (fields["Wohnen"], fields["Freizeit"]), (escaped, "50,00")
                )
                self.assertIn('<details class="more" open><summary>Einstellungen', body)
                self.assertIn('<a href="/?monat=2026-12">', body)
                self.assertEqual(self.data(), before)

    def rows(self, page):
        """The text of each category row without its bookings."""
        found = re.findall(
            r'<section class="row[^"]*">(.*?)</section>', page, re.DOTALL
        )
        rows = []
        for each in found:
            each = re.sub(r"<details.*?</details>", "", each, flags=re.DOTALL)
            text = html.unescape(re.sub(r"<[^>]+>", " ", each))
            rows.append(" ".join(text.split()))
        return rows

    def bars(self, page):
        return re.findall(r'<div class="bar"[^>]*><i style="width:([\d.]+)%">', page)

    def spend(self, **spent):
        """Outgoing money of December, put into the named categories."""
        for category, amount in spent.items():
            self.write(f"{category}.csv", row("02.12.2026", amount, "", category))
            [token] = [
                token
                for token, _, _ in self.forms(self.page())
                if token not in self.sorted_tokens
            ]
            self.sorted_tokens.add(token)
            self.post(
                "/categorise",
                {"csrf": self.csrf(), "token": token, "category": category},
            )

    def test_the_rows_say_in_words_how_each_budget_stands(self):
        for category, budget in (
            ("Wohnen", "100"),
            ("Lebensmittel", "100"),
            ("Mobilität", "100"),
            ("Freizeit", "1.000,50"),
        ):
            self.set_budget(category, budget)
        self.spend(Wohnen="-136,00", Lebensmittel="-80,00", Mobilität="-10,00")
        self.spend(Sonstiges="-7,00")

        page = self.page()

        self.assertEqual(
            self.rows(page),
            [
                "Wohnen ▲ 36 € über Budget 136 € von 100 €",
                "Lebensmittel ● fast aufgebraucht 80 € von 100 €",
                "Mobilität ✓ in Ordnung 10 € von 100 €",
                # A budget without a booking has a row, too.
                "Freizeit ✓ in Ordnung 0 € von 1.000,50 €",
                "Sonstiges 7 €",
            ],
        )
        self.assertEqual(self.bars(page), ["100", "80", "10", "0"])
        self.assertEqual(
            re.findall(r'<section class="row ([a-z]+)">', page),
            ["over", "warning", "ok", "ok"],
        )
        self.assertNotIn("Ohne Buchungen", page)

    def test_a_budget_just_used_up_does_not_say_nothing_is_above_it(self):
        self.set_budget("Sonstiges", "100")
        for amount, words in (
            ("-100,00", "▲ Budget aufgebraucht"),
            ("-100,40", "▲ 0,40 € über Budget"),
            ("-101,40", "▲ 1 € über Budget"),
        ):
            with self.subTest(amount=amount):
                self.write("a.csv", row("02.12.2026", amount))

                [text] = self.rows(self.page())

                self.assertIn(words, text)

    def test_a_category_without_bookings_or_budget_is_named_below_the_rows(self):
        self.set_budget("Wohnen", "100")
        self.write("a.csv", row("02.12.2026", "-1,00"))

        page = self.page()

        quiet = "Ohne Buchungen: Lebensmittel, Mobilität, Freizeit"
        self.assertIn(f'<p class="quiet">{quiet}</p>', page)
        self.assertLess(page.rindex('<section class="row'), page.index(quiet))
        self.assertNotIn("0 Buchungen", page)

    def hero(self, page):
        """State, big number and sentences of the month."""
        match = re.search(r'<section class="hero ?([a-z]*)">(.*?)</section>', page)
        texts = re.findall(r">([^<]+)<", match[2] + "<")
        return (match[1], *texts)

    def test_the_big_number_is_what_the_budgets_leave(self):
        self.set_budget("Wohnen", "500")
        self.set_budget("Freizeit", "100")
        self.spend(Freizeit="-30,00")
        # No budget covers it, so it takes nothing away.
        self.spend(Sonstiges="-7,00")

        self.assertEqual(
            self.hero(self.page()),
            (
                "ok",
                "570 €",
                "bleiben für die letzten 8 Tage.",
                "Diesen Monat ist alles in Ordnung.",
            ),
        )

    def test_the_sentence_names_what_is_over_before_what_is_nearly_used_up(self):
        for category in ("Wohnen", "Lebensmittel", "Mobilität", "Freizeit"):
            self.set_budget(category, "100")
        self.spend(Wohnen="-85,00")
        self.assertEqual(self.hero(self.page())[0], "warning")
        self.assertEqual(self.hero(self.page())[-1], "Wohnen wird knapp.")
        self.spend(Lebensmittel="-90,00")
        self.assertEqual(
            self.hero(self.page())[-1], "Lebensmittel und Wohnen werden knapp."
        )
        self.spend(Mobilität="-101,00")
        self.assertEqual(self.hero(self.page())[0], "over")
        self.assertEqual(self.hero(self.page())[-1], "Mobilität ist über dem Budget.")
        self.spend(Freizeit="-200,00")

        page = self.page()

        self.assertEqual(
            self.hero(page)[-1], "Freizeit und Mobilität sind über dem Budget."
        )
        self.assertNotIn("knapp", page)
        self.assertNotIn("alles in Ordnung", page)

    def test_more_than_all_budgets_is_said_in_words(self):
        self.set_budget("Sonstiges", "100")
        self.write("a.csv", row("02.12.2026", "-136,00"))

        self.assertEqual(
            self.hero(self.page()),
            (
                "over",
                "36 €",
                "mehr ausgegeben als alle Budgets, noch 8 Tage.",
                "Sonstiges ist über dem Budget.",
            ),
        )

    def test_a_past_month_is_worded_as_past(self):
        self.set_budget("Sonstiges", "100")
        for amount, expected in (
            (
                "-10,00",
                (
                    "ok",
                    "90 €",
                    "blieben im November 2026 übrig.",
                    "In diesem Monat war alles in Ordnung.",
                ),
            ),
            (
                "-90,00",
                (
                    "warning",
                    "10 €",
                    "blieben im November 2026 übrig.",
                    "Sonstiges wurde knapp.",
                ),
            ),
            (
                "-136,00",
                (
                    "over",
                    "36 €",
                    "mehr als alle Budgets im November 2026.",
                    "Sonstiges war über dem Budget.",
                ),
            ),
        ):
            with self.subTest(amount=amount):
                self.write("a.csv", row("02.11.2026", amount))

                page = self.page("/?monat=2026-11")

                self.assertEqual(self.hero(page), expected)
                self.assertNotIn("Tage", page)

    def test_the_current_month_without_bookings_shows_what_the_budgets_leave(self):
        self.set_budget("Wohnen", "100")

        page = self.page()

        self.assertEqual(self.hero(page)[1], "100 €")
        self.assertIn("Im Dezember 2026 gibt es noch keine Buchungen.", page)
        past = self.page("/?monat=2026-11")
        self.assertIn("Im November 2026 gibt es keine Buchungen.", past)
        self.assertNotIn('class="big"', past)

    def unread(self):
        self.write("kaputt.csv", row("02.12.2026", "x"))

    def assert_no_all_clear(self, page):
        self.assertIn("Die Summen sind unvollständig.", page)
        for claim in ("in Ordnung", 'class="hero ok"', 'class="row ok"'):
            self.assertNotIn(claim, page)

    def test_an_unread_file_takes_the_all_clear_from_the_month(self):
        self.set_budget("Sonstiges", "100")
        for day, month, sentence in (
            ("02.12.2026", "2026-12", "Diesen Monat ist alles in Ordnung."),
            ("02.11.2026", "2026-11", "In diesem Monat war alles in Ordnung."),
        ):
            with self.subTest(month=month):
                self.write("a.csv", row(day, "-10,00"))
                self.assertIn(sentence, self.page(f"/?monat={month}"))
                self.unread()

                page = self.page(f"/?monat={month}")

                self.assert_no_all_clear(page)
                self.assertNotIn('<p class="state">', page)
                self.assertEqual(self.rows(page), ["Sonstiges 10 € von 100 €"])
                self.assertEqual(self.bars(page), ["10"])
                self.assertEqual(self.hero(page)[1], "90 €")
                quiet = "Ohne gelesene Buchungen: Wohnen, Lebensmittel"
                self.assertIn(quiet, page)
                self.assertNotIn("Ohne Buchungen", page)
                (self.folder / "kaputt.csv").unlink()

    def test_with_an_unread_file_no_month_is_said_to_have_no_bookings(self):
        self.unread()
        current = "In den gelesenen Dateien gibt es im Dezember 2026 keine Buchungen."
        earlier = "In den gelesenen Dateien gibt es im November 2026 keine Buchungen."
        for budget in ("", "100"):
            self.set_budget("Wohnen", budget)
            for path, sentence in (("/", current), ("/?monat=2026-11", earlier)):
                with self.subTest(budget=budget, path=path):
                    page = self.page(path)

                    self.assert_no_all_clear(page)
                    self.assertIn(sentence, page)
                    self.assertNotIn("Im Dezember 2026 gibt es", page)
                    self.assertNotIn("Im November 2026 gibt es", page)
                    self.assertNotIn("Ohne Buchungen", page)

    def test_an_unread_file_leaves_the_warnings(self):
        self.set_budget("Sonstiges", "100")
        self.set_budget("Wohnen", "100")
        self.unread()
        for amount, words, sentence in (
            ("-80,00", "● fast aufgebraucht", "Sonstiges wird knapp."),
            ("-136,00", "▲ 36 € über Budget", "Sonstiges ist über dem Budget."),
        ):
            with self.subTest(amount=amount):
                self.write("a.csv", row("02.12.2026", amount))

                page = self.page()

                self.assert_no_all_clear(page)
                self.assertIn(words, self.rows(page)[0])
                self.assertEqual(self.hero(page)[-1], sentence)

    def test_the_budgets_are_entered_under_the_settings(self):
        page = self.page()

        [settings] = re.findall(
            r"<summary>Einstellungen</summary>(.*?)</details>", page, re.DOTALL
        )
        self.assertEqual(settings.count("<form "), 1)
        self.assertEqual(settings.count('action="/settings"'), 1)
        self.assertEqual(list(self.budget_fields(settings)), list(CATEGORIES))
        self.assertEqual(
            re.findall(r"<button[^>]*>(.*?)</button>", settings), ["Speichern"]
        )

    def test_several_names_are_joined_and_take_the_plural(self):
        names = ("Wohnen", "Lebensmittel", "Mobilität")
        for category in names:
            self.set_budget(category, "100")
        for amount, month, sentence in (
            ("-85,00", 12, "Wohnen, Lebensmittel und Mobilität werden knapp."),
            ("-85,00", 11, "Wohnen, Lebensmittel und Mobilität wurden knapp."),
            ("-120,00", 12, "Wohnen, Lebensmittel und Mobilität sind über dem Budget."),
            (
                "-120,00",
                11,
                "Wohnen, Lebensmittel und Mobilität waren über dem Budget.",
            ),
        ):
            with self.subTest(sentence=sentence):
                for path in self.folder.glob("*.csv"):
                    path.unlink()
                # Seen from a later day, the same month is past.
                self.today = TODAY
                self.sorted_tokens.clear()
                self.spend(**dict.fromkeys(names, amount))
                self.today = TODAY if month == 12 else date(2027, 1, 5)

                page = self.page("/?monat=2026-12")

                self.assertEqual(self.hero(page)[-1], sentence)

    def test_the_days_left_are_worded(self):
        self.set_budget("Sonstiges", "100")
        for spent, day, words in (
            ("-10,00", 29, "bleiben für die letzten 2 Tage."),
            ("-10,00", 30, "bleiben für den letzten Tag."),
            ("-10,00", 31, "bleiben für heute."),
            ("-110,00", 29, "mehr ausgegeben als alle Budgets, noch 2 Tage."),
            ("-110,00", 30, "mehr ausgegeben als alle Budgets, noch 1 Tag."),
            ("-110,00", 31, "mehr ausgegeben als alle Budgets."),
        ):
            with self.subTest(spent=spent, day=day):
                self.write("a.csv", row("02.12.2026", spent))
                self.today = date(2026, 12, day)

                self.assertEqual(self.hero(self.page())[2], words)

    def test_an_excess_below_half_a_euro_is_not_shown_as_nothing(self):
        self.set_budget("Sonstiges", "100")
        self.write("a.csv", row("02.12.2026", "-100,40"))

        self.assertEqual(self.hero(self.page())[1], "0,40 €")

    def test_more_money_back_than_spent_leaves_the_bar_empty(self):
        self.set_budget("Freizeit", "100")
        self.spend(Freizeit="-5,00")
        self.write("b.csv", row("03.12.2026", "20,00", "", "Zurück"))
        token = next(
            token for token, _, _ in self.forms(self.page())
            if token not in self.sorted_tokens
        )  # fmt: skip
        self.post(
            "/categorise",
            {"csrf": self.csrf(), "token": token, "category": "Freizeit"},
        )

        page = self.page()

        self.assertEqual(self.rows(page), ["Freizeit ✓ in Ordnung -15 € von 100 €"])
        self.assertEqual(self.bars(page), ["0"])

    def test_a_budget_that_cannot_be_saved_comes_back_as_typed(self):
        self.set_budget("Wohnen", "900")
        csrf = self.csrf()
        before = self.data()
        self.folder.chmod(0o500)
        self.addCleanup(self.folder.chmod, 0o700)

        response, body = self.save({"csrf": csrf, "budget-Wohnen": "1.234,5"})

        self.assertEqual(response.status, 500)
        self.assertEqual(self.budget_fields(body)["Wohnen"], "1.234,5")
        self.assertIn('<details class="more" open><summary>Einstellungen', body)
        self.assertEqual(self.data(), before)

    def forms(self, page):
        """Token, chosen and offered categories of each category form."""
        found = re.findall(
            r'action="/categorise">.*?name="token" value="([0-9a-f]{64})">'
            r"<select [^>]*>(.*?)</select>",
            page,
        )
        return [
            (
                token,
                re.findall(r'<option value="([^"]*)" selected>', options),
                re.findall(r'<option value="([^"]*)"', options),
            )
            for token, options in found
        ]

    def hidden_fields(self, page):
        """What the first category form sends without being asked."""
        form = page.partition('action="/categorise">')[2].partition("<select")[0]
        return dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', form))

    def test_a_category_is_changed_in_the_booking_list(self):
        # Not the month of today, so that the form has to say which one it was.
        self.write("a.csv", row("02.11.2026", "-5,00", "Kino", "Karten"))
        categories = ["Wohnen", "Lebensmittel", "Mobilität", "Freizeit", "Sonstiges"]
        before = self.page("/?monat=2026-11")
        [(token, chosen, offered)] = self.forms(before)
        self.assertEqual((chosen, offered), (["Sonstiges"], categories))
        form = self.hidden_fields(before)

        response, _ = self.post("/categorise", {**form, "category": "Freizeit"})

        self.assertEqual(response.status, 303)
        self.assertEqual(response.headers["Location"], "/?monat=2026-11")
        page = self.page("/?monat=2026-11")
        self.assertIn('<h3>Freizeit</h3><span class="sum">5 €</span>', page)
        self.assertNotIn("Erstattung", page)
        self.assertNotIn("<h3>Sonstiges</h3>", page)
        self.assertEqual(self.forms(page), [(token, ["Freizeit"], categories)])

    def test_incoming_money_is_assigned_and_shown_as_a_refund(self):
        self.write("a.csv", row("02.12.2026", "4,00", "Erika Muster", "Anteil"))
        [(token, chosen, offered)] = self.forms(self.page())
        self.assertEqual((chosen, offered[0], len(offered)), ([""], "", 6))

        self.post(
            "/categorise",
            {"csrf": self.csrf(), "token": token, "category": "Freizeit"},
        )

        page = self.page()
        row_of = page[page.index("<h3>Freizeit</h3>") :].partition("</section>")[0]
        self.assertIn("-4 €", row_of)
        self.assertIn("02.12. Anteil · Erstattung", row_of)
        self.assertIn("<span>-4,00 €</span>", row_of)
        self.assertNotIn("Einnahmen", page)

    def test_a_refund_is_turned_back_into_income(self):
        self.write(
            "a.csv",
            row("02.12.2026", "-5,00", "Kantine", "Essen"),
            row("03.12.2026", "100,00", "Erika Muster", "Kantine Rest"),
        )
        [(spending, _, _), (income, _, offered)] = self.forms(self.page())
        self.assertNotIn(INCOME, offered)
        form = {"csrf": self.csrf(), "token": spending, "category": "Freizeit"}
        self.post("/categorise", form)
        page = self.page()
        offers = {each: said for each, _, said in self.forms(page)}
        self.assertNotIn(INCOME, offers[spending])
        self.assertIn(INCOME, offers[income])
        self.assertIn(">Einnahme (keine Kategorie)</option>", page)

        response, _ = self.post(
            "/categorise", {**form, "token": income, "category": INCOME}
        )

        self.assertEqual(response.status, 303)
        page = self.page()
        self.assertNotIn("Erstattung", page)
        self.assertIn("<summary>Einnahmen", page)
        offers = {each: said for each, _, said in self.forms(page)}
        self.assertNotIn(INCOME, offers[income])

    def test_a_category_that_cannot_be_saved_stays_chosen(self):
        self.write(
            "a.csv",
            row("02.12.2026", "-5,00", "Kino", "Karten"),
            row("03.12.2026", "4,00", "Erika Muster", "Anteil"),
        )
        csrf = self.csrf()
        (spending, _, _), (income, _, _) = self.forms(self.page())
        before = {each: said for each, said, _ in self.forms(self.page())}
        self.folder.chmod(0o500)
        self.addCleanup(self.folder.chmod, 0o700)
        for place, token, summary in (
            ("category", spending, "<details open><summary>1 Buchung</summary>"),
            ("income", income, '<details class="more" open><summary>Einnahmen'),
        ):
            with self.subTest(place=place):
                response, body = self.post(
                    "/categorise",
                    {"csrf": csrf, "token": token, "category": "Wohnen"},
                )

                self.assertEqual(response.status, 500)
                chosen = {each: said for each, said, _ in self.forms(body)}
                self.assertEqual(chosen, {**before, token: ["Wohnen"]})
                self.assertEqual(body.count(" open>"), 1)
                self.assertIn(summary, body)

    def test_a_form_without_a_category_is_reported(self):
        self.write("a.csv", row("02.12.2026", "4,00", "Erika Muster", "Anteil"))
        [(token, _, _)] = self.forms(self.page())

        response, body = self.post("/categorise", {"csrf": self.csrf(), "token": token})

        self.assertEqual(response.status, 400)
        self.assertIn("Bitte eine Kategorie wählen", body)
        self.assertIsNone(self.data())

    def test_a_sum_just_below_nothing_has_no_sign(self):
        self.write("a.csv", row("02.12.2026", "0,40", "Kiosk", "Pfand"))
        [(token, _, _)] = self.forms(self.page())

        self.post(
            "/categorise",
            {"csrf": self.csrf(), "token": token, "category": "Freizeit"},
        )

        page = self.page()
        self.assertIn('<div class="big">0 €</div>', page)
        self.assertIn('<span class="sum">0 €</span>', page)


if __name__ == "__main__":
    unittest.main()

import http.client
import re
import socket
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path

from unsergeld.app import Household
from unsergeld.store import Store
from unsergeld.web.server import create_server

HEADER = (
    "Buchung;Wertstellungsdatum;Auftraggeber/Empfänger;Buchungstext;"
    "Verwendungszweck;Betrag;Währung"
)
TODAY = date(2026, 12, 23)


def row(day, amount, counterparty="Beispielladen", purpose="Einkauf"):
    return f"{day};{day};{counterparty};Lastschrift;{purpose};{amount};EUR"


class ServerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        household = Household(
            self.folder, Store(self.folder / "unser-geld.json"), today=lambda: TODAY
        )
        server = create_server(household, 0, today=lambda: TODAY)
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

        self.assertIn('<div class="big">1.235 €</div>', page)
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
            ("POST", "/", 501, "Anfrage abgelehnt"),
        ):
            with self.subTest(method=method, path=path):
                response, body = self.request(path, method)

                self.assertEqual(response.status, status)
                self.assertIn(message, body)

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


if __name__ == "__main__":
    unittest.main()

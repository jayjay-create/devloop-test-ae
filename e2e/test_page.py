"""One flow through the page in a real browser.

It needs Playwright, so it lives outside what the system python3 discovers:
.venv/bin/python -B -m unittest e2e/test_page.py
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

PROJECT = Path(__file__).parent.parent


class PageTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        shutil.copytree(PROJECT / "beispiele", temporary.name, dirs_exist_ok=True)
        server = subprocess.Popen(  # noqa: RUF100, S603 - our own program
            [sys.executable, "-B", "-m", "unsergeld", temporary.name, "--port", "0"],
            stdout=subprocess.PIPE,
            encoding="utf-8",
            cwd=PROJECT,
        )
        self.addCleanup(server.communicate)
        self.addCleanup(server.terminate)
        self.url = server.stdout.readline().strip()

    def test_the_page_shows_the_figures_of_the_sample_files(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            complaints = []
            page.on("console", lambda message: complaints.append(message.text))

            page.goto(self.url + "?monat=2026-12")

            expect(page.locator(".big")).to_have_text("1.004 €")
            expect(page.get_by_text("gibt es keine")).to_have_count(0)
            expect(page.get_by_text("unvollständig")).to_have_count(0)
            booking = page.get_by_text("Hausverwaltung Beispiel")
            expect(booking).to_be_hidden()
            page.get_by_text("5 Buchungen").click()
            expect(booking).to_be_visible()

            page.get_by_role("link", name="‹ November 2026").click()

            expect(page.locator(".big")).to_have_text("922 €")
            self.assertEqual(complaints, [])
            browser.close()


if __name__ == "__main__":
    unittest.main()

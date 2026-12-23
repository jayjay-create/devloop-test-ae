"""HTTP on 127.0.0.1, with the checks every request has to pass."""

import re
from collections.abc import Callable
from datetime import date
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs

from unsergeld.app import Household
from unsergeld.model import Month
from unsergeld.web.page import render

_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Type": "text/html; charset=utf-8",
}
_MONTH = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


def _month(query: str) -> Month | None:
    """The month the query asks for, None without one; ValueError for no month."""
    values = parse_qs(query, keep_blank_values=True).get("monat")
    if values is None:
        return None
    match = _MONTH.fullmatch(values[0])
    if len(values) > 1 or not match or match[1] == "0000":
        raise ValueError(query)
    return Month(int(match[1]), int(match[2]))


class _Handler(BaseHTTPRequestHandler):
    timeout = 30

    def __init__(
        self, household: Household, today: Callable[[], date], *args: Any
    ) -> None:
        self._household = household
        self._today = today
        # The base class handles the request inside its constructor.
        super().__init__(*args)

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        # Such a request has no headers, so it names no host to check.
        if self.request_version == "HTTP/0.9":
            self.send_error(HTTPStatus.BAD_REQUEST)
            return False
        # Another name for this address would let a foreign web page read the answer.
        port = self.connection.getsockname()[1]
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in (
            f"127.0.0.1:{port}",
            f"localhost:{port}",
        ):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        return True

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path != "/":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        status, message, month = HTTPStatus.OK, "", None
        try:
            month = _month(query)
        except ValueError:
            status, message = HTTPStatus.BAD_REQUEST, "Ungültiger Monat"
        try:
            view = self._household.view(month)
        except OSError:
            status = HTTPStatus.INTERNAL_SERVER_ERROR
            view, message = None, "Der Ordner kann nicht gelesen werden"
        self._answer(status, render(view, self._today(), message))

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """Also what the base class refuses on its own is answered in German."""
        text = "Seite nicht gefunden" if code == 404 else "Anfrage abgelehnt"
        self.close_connection = True
        self._answer(code, render(None, self._today(), text))

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        pass

    def _answer(self, status: int, page: str) -> None:
        body = page.encode("utf-8", "replace")
        self.send_response(status)
        for name, value in _HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def create_server(
    household: Household, port: int, today: Callable[[], date] = date.today
) -> ThreadingHTTPServer:
    """Bound to 127.0.0.1 only; OSError where the port cannot be had."""
    handler = partial(_Handler, household, today)
    return ThreadingHTTPServer(("127.0.0.1", port), handler)

"""HTTP on 127.0.0.1, with the checks every request has to pass."""

import re
import secrets
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs

from unsergeld.app import Household, check_budget
from unsergeld.german import InputError, parse_amount
from unsergeld.model import (
    CATEGORIES,
    Categorise,
    Command,
    Confirm,
    Exclude,
    Month,
    SetBudget,
    SetOwn,
)
from unsergeld.web.page import budget_field, is_shown_field, render, shown_field

_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Type": "text/html; charset=utf-8",
}
_MONTH = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


_RESTARTED = (
    "Das Programm wurde inzwischen neu gestartet. "
    "Es ist noch nichts gespeichert, bitte klick noch einmal."
)
_MAX_BODY = 65536
_LENGTH = re.compile(r"[0-9]{1,9}")


def _field(fields: dict[str, list[str]], name: str) -> str:
    return fields.get(name, [""])[0]


def _changed(
    fields: dict[str, list[str]], name: str, missing: str
) -> tuple[str, ...] | None:
    """The lines of a settings field, None where they are those the page showed."""
    if name not in fields or shown_field(name) not in fields:
        # A field that was not sent is not one that was emptied.
        raise InputError(missing)
    typed = tuple(_field(fields, name).splitlines())
    # By lines: a browser sends other line breaks than the page holds.
    shown = tuple(_field(fields, shown_field(name)).splitlines())
    return None if typed == shown else typed


def _budget(category: str, typed: tuple[str, ...]) -> Decimal | None:
    """The amount as typed; an empty field takes the budget away."""
    text = "".join(typed).strip()
    if not text:
        return None
    try:
        amount = parse_amount(text)
    except ValueError:
        raise InputError(
            f"Budget {category}: Kein Betrag: {text}. "
            "Schreibt ihn wie 900 oder 1.200,50."
        ) from None
    # Here already, so that the first invalid field of the page is the one named.
    check_budget(category, amount)
    return amount


def _settings(fields: dict[str, list[str]]) -> tuple[Command, ...]:
    """What was changed on the page, in its order."""
    commands: list[Command] = []
    for name in CATEGORIES:
        missing = f"Budget {name}: Der Betrag fehlt"
        typed = _changed(fields, budget_field(name), missing)
        if typed is not None:
            commands.append(SetBudget(name, _budget(name, typed)))
    own = SetOwn(
        _changed(fields, "ibans", "Die eigenen IBANs fehlen"),
        _changed(fields, "names", "Die eigenen Namen fehlen"),
    )
    return (*commands, own)


# What the form sent to each address asks for.
_COMMANDS: dict[str, Callable[[dict[str, list[str]]], tuple[Command, ...]]] = {
    "/confirm": lambda fields: (Confirm(_field(fields, "token")),),
    "/exclude": lambda fields: (Exclude(_field(fields, "token")),),
    "/categorise": lambda fields: (
        Categorise(_field(fields, "token"), _field(fields, "category")),
    ),
    "/settings": _settings,
}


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
        self,
        household: Household,
        today: Callable[[], date],
        csrf: str,
        *args: Any,
    ) -> None:
        self._household = household
        self._today = today
        self._csrf = csrf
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
        self._show(status, month, message)

    def do_POST(self) -> None:
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not _LENGTH.fullmatch(lengths[0]):
            self.send_error(HTTPStatus.LENGTH_REQUIRED)
            return
        if int(lengths[0]) > _MAX_BODY:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        # Read before any refusal: unread bytes would cut the answer off.
        body = self.rfile.read(int(lengths[0])).decode("ascii", "replace")
        fields = parse_qs(body, keep_blank_values=True)
        # Keeps a foreign web page from changing anything through the browser.
        if self.headers.get_all("Origin", []) != [f"http://{self.headers['Host']}"]:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        try:
            month = _month(body)
        except ValueError:
            month = None
        # A refused form comes back as it was sent.
        typed, chosen = None, None
        # /budget and /own: pages of an earlier version still send to them.
        if self.path == "/budget" and "amount" in fields:
            name = budget_field(_field(fields, "category"))
            typed = {name: _field(fields, "amount")}
        elif self.path in ("/settings", "/own"):
            typed = {name: values[0] for name, values in fields.items()}
        elif self.path == "/categorise":
            chosen = (_field(fields, "token"), _field(fields, "category"))
        # Only our own pages hold the token of this start. Asked before the path,
        # so that the forms of an earlier version are answered this way too.
        sent = _field(fields, "csrf").encode()
        if not secrets.compare_digest(sent, self._csrf.encode()):
            if typed is not None:
                # What counts as shown here is what is stored now, so that the
                # next click saves every field that differs from it.
                typed = {
                    name: value
                    for name, value in typed.items()
                    if not is_shown_field(name)
                }
            # Only /confirm is also sent from a list that is folded.
            pressed = _field(fields, "token") if self.path == "/confirm" else ""
            self._show(HTTPStatus.FORBIDDEN, month, _RESTARTED, typed, chosen, pressed)
            return
        if self.path not in _COMMANDS:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            self._household.apply(*_COMMANDS[self.path](fields))
        except InputError as error:
            self._show(HTTPStatus.BAD_REQUEST, month, str(error), typed, chosen)
        except OSError:
            message = "Die Änderung konnte nicht gespeichert werden"
            status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._show(status, month, message, typed, chosen)
        else:
            back = f"/?monat={month.year:04}-{month.month:02}" if month else "/"
            self._answer(HTTPStatus.SEE_OTHER, "", {"Location": back})

    def _show(
        self,
        status: int,
        month: Month | None,
        message: str,
        typed: dict[str, str] | None = None,
        chosen: tuple[str, str] | None = None,
        pressed: str = "",
    ) -> None:
        try:
            view = self._household.view(month)
        except OSError:
            status = HTTPStatus.INTERNAL_SERVER_ERROR
            view, message = None, "Der Ordner kann nicht gelesen werden"
        page = render(view, self._today(), message, self._csrf, typed, chosen, pressed)
        self._answer(status, page)

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """Also what the base class refuses on its own is answered in German."""
        text = "Seite nicht gefunden" if code == 404 else "Anfrage abgelehnt"
        self.close_connection = True
        self._answer(code, render(None, self._today(), text))

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        pass

    def _answer(
        self, status: int, page: str, more: dict[str, str] | None = None
    ) -> None:
        body = page.encode("utf-8", "replace")
        self.send_response(status)
        for name, value in {**_HEADERS, **(more or {})}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def create_server(
    household: Household, port: int, today: Callable[[], date] = date.today
) -> ThreadingHTTPServer:
    """Bound to 127.0.0.1 only; OSError where the port cannot be had."""
    # New with every start, and on no page but our own.
    handler = partial(_Handler, household, today, secrets.token_urlsafe(32))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)

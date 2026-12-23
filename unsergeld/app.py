"""The statements of one folder as the page shows them."""

import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from unsergeld.banks import BANKS, Bank
from unsergeld.core.iban import normalise_iban
from unsergeld.core.merge import merge
from unsergeld.core.rules import categorise
from unsergeld.core.summary import summarise
from unsergeld.core.transfers import classify_transfers
from unsergeld.german import InputError
from unsergeld.model import Command, Month, Own, Statement, UnreadFile, View
from unsergeld.store import Store


def _accounts(statements: Sequence[Statement]) -> set[str]:
    return {
        normalise_iban(each.account_iban)
        for each in statements
        if each.account_iban is not None
    }


class Household:
    def __init__(
        self,
        folder: Path,
        store: Store,
        banks: Sequence[Bank] = BANKS,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._folder = folder
        self._store = store
        self._banks = banks
        self._today = today
        self._lock = threading.Lock()

    def view(self, month: Month | None = None) -> View:
        """Reads every statement anew; never writes."""
        statements = []
        unread = []
        for path in sorted(self._folder.iterdir()):
            # "._" starts the companion files macOS puts beside a file on
            # drives of other systems.
            if path.suffix.lower() != ".csv" or path.name.startswith("._"):
                continue
            try:
                statements.append(self._read(path))
            except OSError:
                unread.append(UnreadFile(path.name, "Datei kann nicht geöffnet werden"))
            except InputError as error:
                unread.append(UnreadFile(path.name, str(error)))
        month = month or Month.of(self._today())
        try:
            data = self._store.load()
        except InputError as error:
            return View(
                month, (), (), Decimal(0), (), tuple(unread), data_error=str(error)
            )
        keyed = classify_transfers(merge(statements), data.own, _accounts(statements))
        entries = categorise(keyed, data.rules, data.decisions)
        view = summarise(entries, month, tuple(unread))
        return replace(view, own_ibans=data.own.ibans, own_names=data.own.names)

    def apply(self, command: Command) -> None:
        """Raises InputError with a German message."""
        # One after another, so that no change gets lost between load and save.
        with self._lock:
            data = self._store.load()
            own = Own(
                tuple(normalise_iban(iban) for iban in command.ibans), command.names
            )
            self._store.save(replace(data, own=own))

    def _read(self, path: Path) -> Statement:
        data = path.read_bytes()
        for bank in self._banks:
            try:
                text = data.decode(bank.encoding)
            except UnicodeDecodeError:
                continue
            statement = bank.read(text)
            if statement is not None:
                return statement
        raise InputError("Zeile 1: Kopfzeile unbekannt")

"""The statements of one folder as the page shows them."""

from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from unsergeld.banks import BANKS, Bank
from unsergeld.core.merge import merge
from unsergeld.core.summary import summarise
from unsergeld.german import InputError
from unsergeld.model import Month, Statement, UnreadFile, View


class Household:
    def __init__(
        self,
        folder: Path,
        banks: Sequence[Bank] = BANKS,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._folder = folder
        self._banks = banks
        self._today = today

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
        return summarise(merge(statements), month, tuple(unread))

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

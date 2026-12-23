"""The statements of one folder as the page shows them."""

import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from unsergeld.banks import BANKS, Bank
from unsergeld.core.iban import normalise_iban
from unsergeld.core.merge import merge, token
from unsergeld.core.rules import categorise
from unsergeld.core.summary import summarise
from unsergeld.core.transfers import classify_transfers
from unsergeld.german import InputError
from unsergeld.model import (
    CATEGORIES,
    Categorise,
    Command,
    Confirm,
    Data,
    Decision,
    Entry,
    Exclude,
    Keyed,
    Month,
    Own,
    Rule,
    SetOwn,
    Statement,
    UnreadFile,
    View,
)
from unsergeld.store import Store

_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_GONE = "Buchung nicht mehr vorhanden"


def _accounts(statements: Sequence[Statement]) -> set[str]:
    return {
        normalise_iban(each.account_iban)
        for each in statements
        if each.account_iban is not None
    }


def _own(ibans: tuple[str, ...], names: tuple[str, ...]) -> Own:
    """As typed into a form: empty lines and repeats are dropped."""
    checked = []
    for text in ibans:
        iban = normalise_iban(text)
        if iban and not _IBAN.fullmatch(iban):
            raise InputError(f"Keine IBAN: {text.strip()}")
        checked.append(iban)
    return Own(
        tuple(dict.fromkeys(filter(None, checked))),
        tuple(dict.fromkeys(filter(None, (name.strip() for name in names)))),
    )


def _evaluate(statements: Sequence[Statement], data: Data) -> list[tuple[Keyed, Entry]]:
    """Every booking of the statements and what it counts as."""
    left_out = {said.booking for said in data.decisions if said.counts is False}
    merged = merge(statements, left_out)
    keyed = classify_transfers(merged, data.own, _accounts(statements))
    entries = categorise(keyed, data.rules, data.decisions)
    return list(zip(keyed, entries, strict=True))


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
        statements, unread = self._statements()
        month = month or Month.of(self._today())
        try:
            data = self._store.load()
        except InputError as error:
            return View(month, (), (), Decimal(0), (), unread, data_error=str(error))
        entries = [entry for _, entry in _evaluate(statements, data)]
        view = summarise(entries, month, unread)
        return replace(view, own_ibans=data.own.ibans, own_names=data.own.names)

    def apply(self, command: Command) -> None:
        """Raises InputError with a German message."""
        # One after another, so that no change gets lost between load and save.
        with self._lock:
            data = self._store.load()
            match command:
                case Confirm(token):
                    data = self._decide(data, token, counts=True)
                case Exclude(token):
                    data = self._decide(data, token, counts=False)
                case Categorise(token, category):
                    data = self._categorise(data, token, category)
                case SetOwn(ibans, names):
                    data = replace(data, own=_own(ibans, names))
            self._store.save(data)

    def _decide(self, data: Data, wanted: str, counts: bool) -> Data:
        each = self._booking(wanted)
        decisions = {said.booking: said for said in data.decisions}
        before = decisions.get(each.key)
        category = None if before is None else before.category
        decisions[each.key] = Decision(each.key, counts, category)
        return replace(data, decisions=tuple(decisions.values()))

    def _categorise(self, data: Data, wanted: str, category: str) -> Data:
        if not category:
            raise InputError("Bitte eine Kategorie wählen")
        if category not in CATEGORIES:
            raise InputError(f"Keine Kategorie: {category}")
        statements, _ = self._statements()
        for keyed, entry in _evaluate(statements, data):
            if entry.token == wanted:
                break
        else:
            raise InputError(_GONE)
        word = entry.booking.counterparty
        # Without a counterparty there is no word for a rule. And a doubtful
        # booking that a user puts somewhere counts: the doubt is settled.
        if not word or entry.doubts:
            decisions = {said.booking: said for said in data.decisions}
            before = decisions.get(keyed.key) or Decision(keyed.key, None, None)
            counts = True if entry.doubts else before.counts
            own = before.category if word else category
            decisions[keyed.key] = Decision(keyed.key, counts, own)
            data = replace(data, decisions=tuple(decisions.values()))
        if not word:
            return data
        # Rules ignore case, so an older one for this word may be spelled otherwise.
        kept = (rule for rule in data.rules if rule.match.casefold() != word.casefold())
        return replace(data, rules=(*kept, Rule(word, category)))

    def _booking(self, wanted: str) -> Keyed:
        statements, _ = self._statements()
        for each in merge(statements):
            if token(each.key) == wanted:
                return each
        raise InputError(_GONE)

    def _statements(self) -> tuple[list[Statement], tuple[UnreadFile, ...]]:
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
        return statements, tuple(unread)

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

"""The statements of one folder as the page shows them."""

import re
import threading
from calendar import monthrange
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from unsergeld.banks import BANKS, Bank
from unsergeld.core.iban import normalise_iban
from unsergeld.core.merge import merge
from unsergeld.core.rules import categorise, matches
from unsergeld.core.summary import summarise
from unsergeld.core.transfers import classify_transfers
from unsergeld.german import InputError
from unsergeld.model import (
    CATEGORIES,
    INCOME,
    BookingKey,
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
    SetBudget,
    SetOwn,
    Statement,
    UnreadFile,
    View,
)
from unsergeld.store import Store

_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")


def _accounts(statements: Sequence[Statement]) -> set[str]:
    return {
        normalise_iban(each.account_iban)
        for each in statements
        if each.account_iban is not None
    }


def _ibans(typed: tuple[str, ...]) -> tuple[str, ...]:
    """As typed into a form: empty lines and repeats are dropped."""
    checked = []
    for text in typed:
        iban = normalise_iban(text)
        if iban and not _IBAN.fullmatch(iban):
            raise InputError(f"Keine IBAN: {text.strip()}")
        checked.append(iban)
    return tuple(dict.fromkeys(filter(None, checked)))


def _names(typed: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(filter(None, (name.strip() for name in typed))))


def _own(own: Own, ibans: tuple[str, ...] | None, names: tuple[str, ...] | None) -> Own:
    return Own(
        own.ibans if ibans is None else _ibans(ibans),
        own.names if names is None else _names(names),
    )


def check_budget(category: str, amount: Decimal | None) -> None:
    if amount is not None and amount < 0:
        raise InputError(f"Budget {category}: Ein Budget kann nicht negativ sein")


def _budget(data: Data, category: str, amount: Decimal | None) -> Data:
    if category not in CATEGORIES:
        raise InputError(f"Keine Kategorie: {category}")
    check_budget(category, amount)
    budgets = dict(data.budgets)
    if amount is None:
        budgets.pop(category, None)
    else:
        # "-0" is nothing, and is not written back with its sign.
        budgets[category] = amount.copy_abs()
    return replace(data, budgets=tuple(budgets.items()))


def _said(data: Data, key: BookingKey) -> Decision:
    """What the user has said about a booking so far."""
    for said in data.decisions:
        if said.booking == key:
            return said
    return Decision(key, None, None)


def _put(data: Data, decision: Decision) -> Data:
    """In place of what was said about its booking before."""
    decisions = {said.booking: said for said in data.decisions}
    decisions[decision.booking] = decision
    return replace(data, decisions=tuple(decisions.values()))


def _as_income(data: Data, key: BookingKey, entry: Entry) -> Data:
    """Takes away whatever makes incoming money a refund."""
    before = _said(data, key)
    counts = True if entry.doubts else before.counts
    after = replace(before, counts=counts, category=None)
    if after != before:
        data = _put(data, after)
    # Every one, or an older rule would take over from a newer one.
    kept = (rule for rule in data.rules if not matches(entry.booking, rule))
    return replace(data, rules=tuple(kept))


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
        today = self._today()
        month = month or Month.of(today)
        try:
            data = self._store.load()
        except InputError as error:
            return View(month, (), (), Decimal(0), (), unread, data_error=str(error))
        entries = [entry for _, entry in _evaluate(statements, data)]
        view = summarise(entries, data.budgets, month, unread)
        days_left = None
        if month == Month.of(today):
            days_left = monthrange(today.year, today.month)[1] - today.day
        return replace(
            view,
            own_ibans=data.own.ibans,
            own_names=data.own.names,
            days_left=days_left,
        )

    def apply(self, *commands: Command) -> None:
        """All of them or none; raises InputError with a German message."""
        # One after another, so that no change gets lost between load and save.
        with self._lock:
            data = self._store.load()
            for command in commands:
                data = self._applied(data, command)
            self._store.save(data)

    def _applied(self, data: Data, command: Command) -> Data:
        match command:
            case Confirm(token):
                return self._decide(data, token, counts=True)
            case Exclude(token):
                return self._decide(data, token, counts=False)
            case Categorise(token, category):
                return self._categorise(data, token, category)
            case SetBudget(category, amount):
                return _budget(data, category, amount)
            case SetOwn(ibans, names):
                return replace(data, own=_own(data.own, ibans, names))

    def _decide(self, data: Data, wanted: str, counts: bool) -> Data:
        keyed, _ = self._find(data, wanted)
        return _put(data, replace(_said(data, keyed.key), counts=counts))

    def _categorise(self, data: Data, wanted: str, category: str) -> Data:
        if not category:
            raise InputError("Bitte eine Kategorie wählen")
        if category not in (*CATEGORIES, INCOME):
            raise InputError(f"Keine Kategorie: {category}")
        keyed, entry = self._find(data, wanted)
        if category == INCOME:
            if entry.booking.amount < 0:
                raise InputError(f"Keine Kategorie: {category}")
            return _as_income(data, keyed.key, entry)
        word = entry.booking.counterparty
        # Without a counterparty there is no word for a rule. And a doubtful
        # booking that a user puts somewhere counts: the doubt is settled.
        if not word or entry.doubts:
            said = _said(data, keyed.key)
            if entry.doubts:
                said = replace(said, counts=True)
            if not word:
                said = replace(said, category=category)
            data = _put(data, said)
        if not word:
            return data
        # Rules ignore case, so an older one for this word may be spelled otherwise.
        kept = (rule for rule in data.rules if rule.match.casefold() != word.casefold())
        return replace(data, rules=(*kept, Rule(word, category)))

    def _find(self, data: Data, wanted: str) -> tuple[Keyed, Entry]:
        """The booking a form names."""
        statements, _ = self._statements()
        for keyed, entry in _evaluate(statements, data):
            if entry.token == wanted:
                return keyed, entry
        raise InputError("Buchung nicht mehr vorhanden")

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

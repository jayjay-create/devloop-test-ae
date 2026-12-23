"""The data file beside the statements."""

import json
import os
import re
import secrets
import stat
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from unsergeld.german import InputError
from unsergeld.model import CATEGORIES, BookingKey, Data, Decision, Own, Rule

_VERSION = 1
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_AMOUNT = re.compile(r"-?[0-9]+(\.[0-9]+)?")


class Store:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Data:
        """A missing file holds nothing yet; InputError for a damaged one."""
        try:
            content = self._path.read_bytes()
        except FileNotFoundError:
            return Data()
        except OSError:
            raise self._refused("kann nicht gelesen werden") from None
        try:
            return _data(json.loads(content.decode("utf-8"), object_pairs_hook=_unique))
        except (ValueError, TypeError, RecursionError):
            raise self._refused("ist beschädigt") from None

    def save(self, data: Data) -> None:
        """Replaces the file as a whole, so it is never left half written.

        Its access mode stays; a new file gets what the umask gives.
        """
        content = json.dumps(_json(data), ensure_ascii=False, indent=2) + "\n"
        try:
            mode = stat.S_IMODE(self._path.stat().st_mode)
        except FileNotFoundError:
            mode = None
        name = f"{self._path.name}{secrets.token_hex(8)}.tmp"
        temporary = self._path.with_name(name)
        try:
            with temporary.open("xb") as file:
                if mode is not None:
                    os.fchmod(file.fileno(), mode)
                file.write(content.encode("utf-8"))
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self._path)
        finally:
            temporary.unlink(missing_ok=True)

    def _refused(self, why: str) -> InputError:
        return InputError(
            f"Die Datei {self._path.name} {why}. Sie bleibt, wie sie ist."
        )


# Everything below raises ValueError or TypeError for what does not have the expected shape.


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("a key stands twice")
    return result


def _object(value: Any, *keys: str) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError(keys)
    return value


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError(value)
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError(value)
    # Half of a character pair could not be written back.
    value.encode("utf-8")
    return value


def _category(value: Any) -> str:
    if value not in CATEGORIES:
        raise ValueError(value)
    return value


def _matching(value: Any, pattern: re.Pattern[str]) -> str:
    if not pattern.fullmatch(_text(value)):
        raise ValueError(value)
    return value


def _date(value: Any) -> date:
    return date.fromisoformat(_matching(value, _DATE))


def _amount(value: Any) -> Decimal:
    return Decimal(_matching(value, _AMOUNT))


def _rule(value: Any) -> Rule:
    rule = _object(value, "type", "match", "category")
    if rule["type"] != "word" or not _text(rule["match"]):
        raise ValueError(rule)
    return Rule(rule["match"], _category(rule["category"]))


def _budget(category: str, value: Any) -> tuple[str, Decimal]:
    amount = _amount(value)
    if amount < 0:
        raise ValueError(value)
    return _category(category), amount


def _decision(value: Any) -> Decision:
    decision = _object(value, "booking", "counts", "category")
    key = _object(
        decision["booking"],
        "booked",
        "value",
        "amount",
        "counterparty",
        "purpose",
        "n",
    )
    # bool is an int to Python, but not to whoever reads the file.
    if type(key["n"]) is not int or key["n"] < 1:
        raise ValueError(key["n"])
    counts, category = decision["counts"], decision["category"]
    if counts is not None and type(counts) is not bool:
        raise ValueError(counts)
    return Decision(
        BookingKey(
            _date(key["booked"]),
            _date(key["value"]),
            _amount(key["amount"]),
            _text(key["counterparty"]),
            _text(key["purpose"]),
            key["n"],
        ),
        counts,
        None if category is None else _category(category),
    )


def _data(value: Any) -> Data:
    data = _object(value, "version", "rules", "budgets", "decisions", "own")
    if type(data["version"]) is not int or data["version"] != _VERSION:
        raise ValueError(data["version"])
    budgets = data["budgets"]
    if not isinstance(budgets, dict):
        raise TypeError(budgets)
    decisions = tuple(_decision(each) for each in _list(data["decisions"]))
    if len({each.booking for each in decisions}) != len(decisions):
        raise ValueError("two decisions for one booking")
    own = _object(data["own"], "ibans", "names")
    return Data(
        tuple(_rule(each) for each in _list(data["rules"])),
        tuple(_budget(name, amount) for name, amount in budgets.items()),
        decisions,
        Own(
            tuple(_text(each) for each in _list(own["ibans"])),
            tuple(_text(each) for each in _list(own["names"])),
        ),
    )


def _json(data: Data) -> dict[str, Any]:
    return {
        "version": _VERSION,
        "rules": [
            {"type": "word", "match": rule.match, "category": rule.category}
            for rule in data.rules
        ],
        "budgets": {name: f"{amount:f}" for name, amount in data.budgets},
        "decisions": [
            {
                "booking": {
                    "booked": each.booking.booked.isoformat(),
                    "value": each.booking.value.isoformat(),
                    "amount": f"{each.booking.amount:f}",
                    "counterparty": each.booking.counterparty,
                    "purpose": each.booking.purpose,
                    "n": each.booking.n,
                },
                "counts": each.counts,
                "category": each.category,
            }
            for each in data.decisions
        ],
        "own": {"ibans": list(data.own.ibans), "names": list(data.own.names)},
    }

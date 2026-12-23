"""The banks whose exports are read."""

from typing import Protocol

from unsergeld.banks import dkb, ing
from unsergeld.model import Statement


class Bank(Protocol):
    name: str
    encoding: str

    def read(self, text: str) -> Statement | None:
        """None: not this bank's header. InputError("Zeile N: ..."): broken."""


BANKS: tuple[Bank, ...] = (ing.Ing(), dkb.Dkb())

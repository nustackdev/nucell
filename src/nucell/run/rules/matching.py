"""Which of the bound rules are for a cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import Null, is_null
from nucell.cell.find import reader
from nucell.lang.selector import parse_selector

from .fabric import Rules, RulesRef


if TYPE_CHECKING:
    from nucell.cell.find import Reader


__all__ = ["transforms_for"]


@nu.host
def _TransformsFor(rules: Rules | Null, cell: str, reader: Reader) -> list[nu.Transform]:  # noqa: N802
    if is_null(rules):
        return []
    # The first rule is the outermost, so its transform comes last.
    return [
        transform
        for selector, transform in reversed(rules.pairs)
        if reader.matches(cell, parse_selector(selector))
    ]


def transforms_for(cell: nu.StrArg) -> nu.Nu:
    """The transforms of the bound rules that ``cell`` matches, in the order to apply them."""
    # One reader for all, so that what several rules look at is read once.
    return _TransformsFor(RulesRef(), cell, reader())

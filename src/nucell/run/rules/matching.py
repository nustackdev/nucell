"""Which of the bound rules are for a cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import Null, is_null
from nucell.cell.find import Reader
from nucell.lang.selector import parse_selector
from nucell.store import Store

from .fabric import Rules, RulesRef


if TYPE_CHECKING:
    from collections.abc import Mapping


__all__ = ["transforms_for"]


@nu.host
def _TransformsFor(  # noqa: N802
    rules: Rules | Null, cell: str, cells: Mapping, children: Mapping, parents: Mapping
) -> list[nu.Transform]:
    if is_null(rules):
        return []
    # One for all, so that what several rules look at is read once.
    reader = Reader(cells, children, parents)
    # The first rule is the outermost, so its transform comes last.
    return [
        transform
        for selector, transform in reversed(rules.pairs)
        if reader.matches(cell, parse_selector(selector))
    ]


def transforms_for(cell: nu.StrArg) -> nu.Nu:
    """The transforms of the bound rules that ``cell`` matches, in the order to apply them."""
    return _TransformsFor(
        RulesRef(), cell, Store.cells, Store.cell_children, Store.indexes.cells.parent
    )

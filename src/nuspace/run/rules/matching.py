"""Which of the bound rules are for a cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import Null, is_null
from nuspace.cell.find import fits, line_of
from nuspace.lang.selector import parse_selector
from nuspace.store import Space

from .fabric import Rules, RulesRef


if TYPE_CHECKING:
    from collections.abc import Mapping


__all__ = ["transforms_for"]


@nu.host
def _TransformsFor(  # noqa: N802
    rules: Rules | Null, cell: str, nodes: Mapping, parents: Mapping
) -> list[nu.Transform]:
    if is_null(rules):
        return []
    # A list, so that what several rules look at is read once.
    line = list(line_of(cell, nodes, parents))
    # The first rule is the outermost, so its transform comes last.
    return [
        transform
        for selector, transform in reversed(rules.pairs)
        if fits(parse_selector(selector), line)
    ]


def transforms_for(cell: nu.StrArg) -> nu.Nu:
    """The transforms of the bound rules that ``cell`` matches, in the order to apply them."""
    return _TransformsFor(RulesRef(), cell, Space.nodes, Space.indexes.parents)

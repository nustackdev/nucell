"""Cells by the words in their class."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell import Cells
from nucell.errors import Refused


if TYPE_CHECKING:
    from nu.lang import NoneArg
    from nucell.cell import Cell


__all__ = ["ancestors_by_class", "children_by_class", "descendants_by_class"]


@nu.host
def _Words(classes: object) -> set[str]:  # noqa: N802
    """``classes`` as a set. A bare text is refused, or its letters would be the words."""
    if isinstance(classes, str):
        msg = f"the classes {classes!r} are a text, not a list of words"
        raise Refused(msg)
    return set(classes)


def _with_class(cells: Cells, classes: nu.ListArg[str]) -> Cells:
    def fit(words: nu.Ref) -> nu.Nu:
        return cells.filter(lambda c: nu.Set(words).issubset(nu.set(c.cls)))

    return Cells(kv.atomic(nu.let(fit, words=_Words(classes))))


def descendants_by_class(
    cell: Cell, classes: nu.ListArg[str], depth: nu.IntArg | NoneArg = None
) -> Cells:
    """The cells inside ``cell`` that have all of ``classes``, in tree order.

    ::

        descendants_by_class(team, ["web", "wide"])

    Args:
        cell: The cell to start from. It is not among them.
        classes: A list of words. With none, any cell will do.
        depth: As for :meth:`Cell.descendants <nucell.cell.Cell.descendants>`.

    Raises:
        Refused: ``classes`` is a text and not a list.
    """
    return _with_class(cell.descendants(depth), classes)


def children_by_class(cell: Cell, classes: nu.ListArg[str]) -> Cells:
    """The cells directly inside ``cell`` that have all of ``classes``, in order."""
    return descendants_by_class(cell, classes, depth=1)


def ancestors_by_class(cell: Cell, classes: nu.ListArg[str]) -> Cells:
    """The cells above ``cell`` that have all of ``classes``, the nearest first."""
    return _with_class(cell.ancestors(), classes)

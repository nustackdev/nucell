"""Cells by an attribute, and by its value."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.cell import Cells


if TYPE_CHECKING:
    import nu
    from nu.lang import NoneArg
    from nucell.cell import AttributeArg, Cell


__all__ = ["ANY", "ancestors_by_attribute", "children_by_attribute", "descendants_by_attribute"]


#: Any value will do.
ANY = UNSET


def _with_attribute(cells: Cells, name: nu.StrArg, value: AttributeArg | Unset) -> Cells:
    def fits(c: Cell) -> nu.Nu:
        if value is ANY:
            return c.attributes.contains(name)
        # No attribute is a tuple, so one that is not there equals nothing, not even a NULL.
        return c.attributes.get_item(name, ()) == value

    return Cells(kv.atomic(cells.filter(fits)))


def descendants_by_attribute(
    cell: Cell,
    name: nu.StrArg,
    value: AttributeArg | Unset = ANY,
    depth: nu.IntArg | NoneArg = None,
) -> Cells:
    """The cells inside ``cell`` that have the attribute ``name``, in tree order.

    ::

        descendants_by_attribute(team, "icon")
        descendants_by_attribute(team, "icon", "bot")

    Args:
        cell: The cell to start from. It is not among them.
        name: The name of the attribute.
        value: What it has to be, compared as in Python: ``3`` is ``3.0`` and not ``"3"``,
            ``True`` is ``1`` and ``False`` is ``0``. Left out, any will do.
        depth: As for :meth:`Cell.descendants <nucell.cell.Cell.descendants>`.
    """
    return _with_attribute(cell.descendants(depth), name, value)


def children_by_attribute(cell: Cell, name: nu.StrArg, value: AttributeArg | Unset = ANY) -> Cells:
    """The cells directly inside ``cell`` that have the attribute, in order."""
    return descendants_by_attribute(cell, name, value, depth=1)


def ancestors_by_attribute(cell: Cell, name: nu.StrArg, value: AttributeArg | Unset = ANY) -> Cells:
    """The cells above ``cell`` that have the attribute, the nearest first."""
    return _with_attribute(cell.ancestors(), name, value)

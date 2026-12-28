"""The shapes of a cell in the store."""

from __future__ import annotations

import nu
import nustd.kv as kv


__all__ = [
    "CellIds",
    "CellIndexes",
    "CellShape",
    "ChildIds",
    "ChildNames",
    "Content",
]


class CellShape(nu.Shape):
    """A cell itself. Says nothing about where it is."""

    #: Absent while the cell has none.
    name = kv.StrRef.slot()
    #: Its class, a list of slugs. ``class`` is taken in Python.
    cls = kv.PrimitiveListRef.slot()
    #: By attribute name. A str, int, float or bool each.
    attributes = kv.DictRef.slot(object)


class ChildIds(nu.Shape):
    """The children of one cell."""

    #: By cell id, in order. Always ``True``.
    ids = kv.OrderedDictRef.slot(bool)


class Content(nu.Shape):
    """What a cell holds of a Spec."""

    #: The id of the Spec.
    spec = kv.StrRef.slot()
    #: Of the Spec, as it was given.
    version = kv.StrRef.slot()
    #: Python source that sets ``args``, a dict. ``""`` for none.
    args = kv.StrRef.slot()


class ChildNames(nu.Shape):
    """The names taken under one parent."""

    #: By the name of a child: its id.
    ids = kv.DictRef.slot(str)


class CellIds(nu.Shape):
    """Some cells, in no order that means something."""

    #: By cell id. Always ``True``.
    ids = kv.DictRef.slot(bool)


class CellIndexes(nu.Shape):
    """What is found of cells without a scan. Written in the same commit as the fact."""

    #: By cell id: the id of its parent. Absent for a cell that has none.
    parent = kv.DictRef.slot(str)
    #: By the id of a parent: its children by name.
    child = kv.DictRef.slot(ChildNames)
    # What is by a word lists the cells that have it. Such a row is there once a cell had the
    # word, and stays when the last one is gone.
    #: By name, wherever they are.
    by_name = kv.DictRef.slot(CellIds)
    #: By each word of their class.
    by_class = kv.DictRef.slot(CellIds)
    #: By the name of an attribute, whatever its value.
    by_attribute = kv.DictRef.slot(CellIds)
    #: By the id of the Spec they hold.
    by_spec = kv.DictRef.slot(CellIds)
    #: By the id of a cell with no parent. Root is one. Always ``True``.
    tops = kv.DictRef.slot(bool)

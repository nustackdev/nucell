"""Where entities sit: ``State.entities[kind][cell id][key]``.

kv takes no container as a dict value, so the levels are declared ``object``
in ``State`` and named as the containers they are with ``.to()``: the kinds and
the cells of a kind as log dicts, by :mod:`nuspace_std.state.refs`, the items of
a cell as an ordered dict of the kind, here. Every access goes through the two,
so each level is always read as the same kind of container.

Levels are made on the first write under them. A collection never written does
not exist: ``exists()`` is False, and listing it raises.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nustd.kv as kv
from nuspace.cell.walk import known
from nuspace.run import Here
from nuspace_std.state.refs import nodes

from .base import kind_name


if TYPE_CHECKING:
    import nu

    from .base import Entity


__all__ = ["collection", "item", "items_at"]


def items_at(kind: type[Entity], id: nu.StrArg) -> kv.OrderedDictRef:
    """As :func:`collection`, for an id that the store just gave out. It is not looked up."""
    return nodes(kind_name(kind))[id].to(kv.OrderedDictRef.slot(kind))


def collection(kind: type[Entity], cell: nu.StrArg = Here.cell) -> kv.OrderedDictRef:
    """The items of ``kind`` that ``cell`` keeps: a kv ref to an ordered dict by key, each typed as ``kind``.

    Its dict surface is all there is to it: ``[key]`` (a ``kind`` ref),
    ``keys()``, ``get_item``, ``set_item``, ``del_item``, ``contains``,
    ``.erase()``. A write to a new key adds it at the end. As with
    :func:`~nuspace_std.state.state`, the items are the cell's, not a run's.

    Args:
        kind: The kind, a class.
        cell: The cell, by id or as a ``Cell``. Left out, the one whose
            program is running.

    Raises:
        Missing: No such cell, when it is read, written or watched.
        TypeError: ``kind`` is no Entity subclass, at build.
    """
    return items_at(kind, known(cell))


def item(kind: type[Entity], key: nu.StrArg, cell: nu.StrArg = Here.cell) -> kv.ShapeRef:
    """One item of :func:`collection`, by its key. Writing a field of a new key adds the item."""
    return collection(kind, cell)[key]

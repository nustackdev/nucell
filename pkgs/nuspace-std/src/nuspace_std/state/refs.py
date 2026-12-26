"""``state``: what a cell keeps. And the levels of ``State.entities``, named as the containers they are."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell.walk import known
from nuspace.run import Here

from .shapes import State


__all__ = ["keys_of", "nodes", "state"]


def state(shape: type[nu.Shape], cell: nu.StrArg = Here.cell) -> kv.ShapeRef:
    """What ``cell`` keeps, as ``shape``: a kv ref to read, write and watch.

    ::

        class Counter(nu.Shape):
            value = kv.IntRef.slot()

        count = state(Counter).value
        kv.atomic(count.set(count.fallback(0) + 1))

    It is the cell's, not a run's: all its runs share it, and it stays when the
    cell is moved or detached. Two shapes on one cell share the slots of the
    same name, and setting or erasing one whole replaces both. Like any kv ref
    it needs a bracket around it. What was never written reads NULL.

    Args:
        shape: The shape, a class.
        cell: The cell, by id or as a :class:`~nuspace.cell.Cell`, as in every
            op. A path is given as ``Cell.from_path(...)``. Left out, the one
            whose program is running.

    Raises:
        Missing: No such cell, when it is read, written or watched.
    """
    return State.nodes[known(cell)].to(kv.ShapeRef.slot(shape))


def nodes(kind: nu.StrArg) -> kv.LogDictRef:
    """The level of one kind, ``State.entities[kind]``: its cells, by id, in the order they first held one."""
    return State.entities[kind].to(kv.LogDictRef.slot(object))


def keys_of(ref: nu.Ref) -> nu.List:
    """The keys of a container as a list, ``[]`` when it was never written."""
    return nu.List(nu.If(ref.exists(), nu.list(ref.keys()), nu.Literal([])))

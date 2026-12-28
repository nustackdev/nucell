"""Putting one parent around many cells, and taking it away: ``wrap_all`` and ``unwrap``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell.reach import CELLS, known
from nucell.errors import Refused
from nucell.store import Store
from nucell.tree.walk import up

from .checks import Args, every, free_name, take_name, taken
from .entry import checked, child_before, has_parent, leave, leave_all, seat, seat_all, staying


if TYPE_CHECKING:
    from .checks import CellsArg, Change


__all__ = ["unwrap", "wrap_all"]


def wrap_all(cells: CellsArg, parent: nu.StrArg) -> Change:
    """Put ``parent`` where the first of ``cells`` is, and all of them into it."""
    first, parents = nu.Str(Args.cells.keys().iter().first("")), Store.indexes.cells.parent
    children = Store.cell_children[parents[first]].ids

    def around(box: nu.Ref) -> nu.Nu:
        def wrapped(outer: nu.Ref, at: nu.Ref, last: nu.Ref, line: nu.Ref) -> nu.Nu:
            in_itself = nu.Reject(
                Args.cells.contains(box), "cell ", box, " is one of them", exc_cls=Refused
            )
            in_place = Store.cell_children[outer].ids.contains(box)
            return (
                in_itself
                >> checked(box, outer, line)
                >> every(lambda cell: checked(cell, outer, line))
                >> leave_all(box)
                >> nu.IfDo(in_place.not_(), leave(box))
                >> seat(box, outer, at)
                >> seat_all(box, last)
            )

        within = Store.cell_children[box].ids
        return has_parent(first) >> nu.let(
            wrapped,
            outer=parents[first],
            at=staying(children, child_before(children, first), besides=box),
            last=staying(within, within.last(default="")),
            line=up(CELLS, parents[first]).to_list(),
        )

    some = nu.IfDo(Args.cells.len() > 0, nu.let(around, box=known(parent)))
    return kv.atomic(nu.let(Args, some, cells=taken(cells)))


def unwrap(cells: CellsArg) -> Change:
    """Detach the parents of ``cells``, and put all children of each where it was."""
    parents, rows = Store.indexes.cells.parent, Store.cell_children

    def lifted(box: nu.Ref) -> nu.Nu:
        """The children of ``box`` go after it, one after the other, and it is taken out.

        Not by ``leave`` and ``seat``: those free and take names on the way, and
        here a cell may have the name of any parent that goes, also a later one.
        """
        inside = rows[box].ids

        def out(outer: nu.Ref, at: nu.Ref) -> nu.Nu:
            children = rows[outer].ids
            each = nu.ForEachDo(
                nu.list(inside.keys()),
                lambda cell: (
                    inside.del_item(cell)
                    >> children.insert_after(at, cell)
                    >> parents.set_item(cell, outer)
                    >> at.set(cell)
                ),
            )
            gone = children.del_item(box) >> parents.del_item(box)
            return each >> gone >> Store.indexes.cells.tops.set_item(box, True)

        return nu.let(out, outer=parents[box], at=box)

    def unwrapped(boxes: nu.Ref, left: nu.Ref) -> nu.Nu:
        return (
            nu.ForEachDo(boxes, has_parent)
            >> nu.ForEachDo(left, lambda cell: free_name(cell, parents[cell]))
            >> nu.ForEachDo(boxes, lambda box: free_name(box, parents[box]))
            >> nu.ForEachDo(boxes, lifted)
            >> nu.ForEachDo(left, lambda cell: take_name(cell, parents[cell]))
        )

    boxes = (
        Args.cells.keys()
        .iter()
        .filter(lambda cell: parents.contains(cell))
        .map(lambda cell: parents[cell])
        .unique()
        .to_list()
    )

    def with_children(boxes: nu.Ref) -> nu.Nu:
        left = (
            nu.List(boxes)
            .iter()
            .map(lambda box: nu.list(rows[box].ids.keys()))
            .flatten()
            .filter(lambda cell: nu.List(boxes).contains(cell).not_())
            .to_list()
        )
        return nu.let(unwrapped, boxes=boxes, left=left)

    return kv.atomic(nu.let(Args, nu.let(with_children, boxes=boxes), cells=taken(cells)))

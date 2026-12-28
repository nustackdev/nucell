"""Changes of where a cell is: placing it, moving it, taking it out.

Every place comes down to one question: which child of the parent does a cell
go right after? ``""`` stands for none of them, the start.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.cell.reach import CELLS, known
from nucell.errors import Refused
from nucell.store import ROOT, Store
from nucell.tree.walk import up

from .checks import Args, change_every, every, free_name, take_name, taken


if TYPE_CHECKING:
    from collections.abc import Callable

    from .checks import CellsArg, Change


__all__ = [
    "after",
    "append",
    "before",
    "checked",
    "child_before",
    "detach",
    "has_parent",
    "leave",
    "leave_all",
    "prepend",
    "replace_children",
    "replace_with",
    "seat",
    "seat_all",
    "staying",
    "take_out",
]


# --- the parts ---


def child_before(children: nu.Ref, id: nu.StrArg) -> nu.Nu:
    """The child right before ``id``, or ``""``."""
    return children.reversed_keys(before=id, limit=1).iter().first("")


def staying(children: nu.Ref, start: nu.StrArg, besides: nu.StrArg = "") -> nu.Nu:
    """``start``, or the nearest child before it that does not move: not one of ``Args.cells`` or ``besides``."""
    return nu.StepUntil(
        start,
        lambda id: child_before(children, id),
        lambda id: nu.Or(id == "", nu.And(id != besides, Args.cells.contains(id).not_())),
        limit=Args.cells.len() + 2,
    )


def not_root(cell: nu.Ref) -> nu.Nu:
    """Refuse root, which is a top for good."""
    return nu.Reject(cell == ROOT, "root can't be moved", exc_cls=Refused)


def has_parent(cell: nu.Ref) -> nu.Nu:
    """Refuse a place next to ``cell`` when it has no parent."""
    placed = Store.indexes.cells.parent.contains(cell)
    return nu.Ensure(
        placed, "cell ", cell, " has no parent, so nothing is next to it", exc_cls=Refused
    )


def checked(cell: nu.Ref, parent: nu.Ref, line: nu.Ref) -> nu.Nu:
    """Refuse a ``cell`` that can't go under ``parent``. ``line`` is that one and all above it."""
    return (
        not_root(cell)
        >> nu.Ensure(
            Store.cells[cell].name.exists(), "cell ", cell, " has no name", exc_cls=Refused
        )
        >> nu.Reject(
            nu.List(line).contains(cell), "cell ", parent, " is inside ", cell, exc_cls=Refused
        )
    )


def leave(cell: nu.Ref) -> nu.Nu:
    """Take ``cell`` from where it is: out of its parent, or off the list of the tops."""
    parents = Store.indexes.cells.parent
    children = Store.cell_children[parents[cell]].ids
    out = free_name(cell, parents[cell]) >> children.del_item(cell) >> parents.del_item(cell)
    return nu.IfDo(parents.contains(cell), out, Store.indexes.cells.tops.del_item(cell))


def take_out(cell: nu.Ref) -> nu.Nu:
    """Make ``cell`` a top. One that is a top already is left as it is."""
    indexes = Store.indexes.cells
    out = leave(cell) >> indexes.tops.set_item(cell, True)
    return nu.IfDo(indexes.parent.contains(cell), out)


def seat(cell: nu.Ref, parent: nu.Ref, at: nu.Ref) -> nu.Nu:
    """Put ``cell`` right after the child ``at`` of ``parent``, or first when that is ``""``.

    It is a child already or has left where it was. A child that is there
    already is left alone. One that is not only gets another position. Its
    entry is written again as it was, for those who watch it.
    """
    children = Store.cell_children[parent].ids

    def put(there: nu.Ref) -> nu.Nu:
        move = nu.IfDo(
            at != "", children.move(cell, after=at), children.move(cell, before=there)
        ) >> children.set_item(cell, True)
        insert = take_name(cell, parent) >> nu.IfDo(
            at != "",
            children.insert_after(at, cell),
            nu.IfDo(
                there != "", children.insert_before(there, cell), children.set_item(cell, True)
            ),
        )
        entered = nu.IfDo(children.contains(cell), move, insert)
        return nu.IfDo(there != cell, entered >> Store.indexes.cells.parent.set_item(cell, parent))

    next_one = children.keys(after=at, limit=1).iter().first("")
    return nu.let(put, there=nu.If(at != "", next_one, children.first(default="")))


def leave_all(parent: nu.Ref) -> nu.Nu:
    """Take ``Args.cells`` from where they are, but those that are in ``parent`` already.

    All leave before the first one enters, so a name that one gives up is free for another.
    """
    children = Store.cell_children[parent].ids
    return every(lambda cell: nu.IfDo(children.contains(cell).not_(), leave(cell)))


def seat_all(parent: nu.Ref, at: nu.Ref) -> nu.Nu:
    """Put ``Args.cells`` side by side right after the child ``at`` of ``parent``. Moves ``at`` along."""
    return every(lambda cell: seat(cell, parent, at) >> at.set(cell))


def _place(
    parent: nu.StrArg, start: Callable[[nu.Ref], nu.Nu], *, out: nu.ListArg[str] | Unset = UNSET
) -> nu.Nu:
    """Check ``Args.cells`` and put them under ``parent``.

    Args:
        parent: The id of the parent.
        start: From the children of the parent to the one the cells go after.
            When that one moves too, it is the nearest before it that stays.
        out: The ids of children to detach. Those that are placed stay.
    """

    def placed(parent: nu.Ref, at: nu.Ref, line: nu.Ref) -> nu.Nu:
        checks = every(lambda cell: checked(cell, parent, line))
        moved = leave_all(parent) >> seat_all(parent, at)
        if out is UNSET:
            return checks >> moved
        stays = Args.cells.contains
        outs = nu.ForEachDo(out, lambda id: nu.IfDo(stays(id).not_(), take_out(id)))
        return checks >> outs >> moved

    children = Store.cell_children[parent].ids
    return nu.let(
        placed,
        parent=parent,
        at=staying(children, start(children)),
        line=up(CELLS, parent).to_list(),
    )


def _place_into(
    parent: nu.StrArg, cells: tuple[CellsArg, ...], start: Callable[[nu.Ref], nu.Nu], **more: object
) -> nu.Nu:
    """Place ``cells`` under ``parent``."""
    return kv.atomic(
        nu.let(Args, _place(Args.parent, start, **more), parent=known(parent), cells=taken(*cells))
    )


def _place_beside(
    cell: nu.StrArg, cells: tuple[CellsArg, ...], start: Callable[[nu.Ref], nu.Nu], **more: object
) -> nu.Nu:
    """Place ``cells`` under the parent of ``cell``."""
    placed = has_parent(Args.cell) >> _place(Store.indexes.cells.parent[Args.cell], start, **more)
    return kv.atomic(nu.let(Args, placed, cell=known(cell), cells=taken(*cells)))


# --- the ops ---


def append(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Put cells into ``parent`` as its last children."""
    return _place_into(parent, cells, lambda children: children.last(default=""))


def prepend(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Put cells into ``parent`` as its first children."""
    return _place_into(parent, cells, lambda children: "")


def before(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` right before ``cell``."""
    return _place_beside(cell, cells, lambda children: child_before(children, Args.cell))


def after(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` right after ``cell``."""
    return _place_beside(cell, cells, lambda children: Args.cell)


def replace_with(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` where ``cell`` is and detach that one, unless it is one of them."""
    return _place_beside(
        cell,
        cells,
        lambda children: child_before(children, Args.cell),
        out=nu.List.of(Args.cell),
    )


def replace_children(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Make ``cells`` the children of ``parent``, and detach the ones it had."""
    children = Store.cell_children[Args.parent].ids
    return _place_into(parent, cells, lambda children: "", out=nu.list(children.keys()))


def detach(cell: CellsArg) -> Change:
    """Take a cell, or each of many, out from under its parent."""
    return change_every(cell, every(lambda cell: not_root(cell) >> take_out(cell)))

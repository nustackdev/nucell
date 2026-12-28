"""Changes of where a cell is: placing it, moving it, taking it out.

Every place comes down to one question: which child of the parent does a cell
go right after? ``""`` stands for none of them, the start.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.cell.walk import known, up
from nucell.errors import Refused
from nucell.store import ROOT, Store

from .checks import Args, change_each, free_name, given, take_name, taken


if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from .checks import CellsArg, Change


__all__ = [
    "after",
    "append",
    "attach",
    "before",
    "checked",
    "child_before",
    "detach",
    "has_parent",
    "leave",
    "leave_all",
    "place",
    "prepend",
    "replace_children",
    "replace_with",
    "seat",
    "seat_all",
    "side_fits",
    "spot",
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


def not_root(cell: nu.Ref, change: str) -> nu.Nu:
    """Refuse root."""
    return nu.Reject(cell == ROOT, "root can't be ", change, exc_cls=Refused)


def has_parent(cell: nu.Ref) -> nu.Nu:
    """Refuse a place next to ``cell`` when it has no parent."""
    placed = Store.indexes.parents.contains(cell)
    return nu.Ensure(
        placed, "cell ", cell, " has no parent, so nothing is next to it", exc_cls=Refused
    )


def checked(cell: nu.Ref, parent: nu.Ref, line: nu.Ref) -> nu.Nu:
    """Refuse a ``cell`` that can't go under ``parent``. ``line`` is that one and all above it."""
    return (
        not_root(cell, "attached")
        >> nu.Ensure(
            Store.cells[cell].name.exists(), "cell ", cell, " has no name", exc_cls=Refused
        )
        >> nu.Reject(
            nu.List(line).contains(cell), "cell ", parent, " is inside ", cell, exc_cls=Refused
        )
    )


def leave(cell: nu.Ref) -> nu.Nu:
    """Take ``cell`` from where it is: out of its parent, or off the list of the detached."""
    parents = Store.indexes.parents
    children = Store.entries[parents[cell]].children
    out = free_name(cell, parents[cell]) >> children.del_item(cell) >> parents.del_item(cell)
    return nu.IfDo(parents.contains(cell), out, Store.indexes.detached.del_item(cell))


def take_out(cell: nu.Ref) -> nu.Nu:
    """Detach ``cell``. One with no parent is left as it is."""
    indexes = Store.indexes
    out = leave(cell) >> indexes.detached.set_item(cell, True)
    return nu.IfDo(indexes.parents.contains(cell), out)


def seat(cell: nu.Ref, parent: nu.Ref, at: nu.Ref) -> nu.Nu:
    """Put ``cell`` right after the child ``at`` of ``parent``, or first when that is ``""``.

    It is a child already or has left where it was. A child that is there
    already is left alone. One that is not only gets another position. Its
    entry is written again as it was, for those who watch it.
    """
    children = Store.entries[parent].children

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
        return nu.IfDo(there != cell, entered >> Store.indexes.parents.set_item(cell, parent))

    next_one = children.keys(after=at, limit=1).iter().first("")
    return nu.let(put, there=nu.If(at != "", next_one, children.first(default="")))


def leave_all(parent: nu.Ref) -> nu.Nu:
    """Take ``Args.cells`` from where they are, but those that are in ``parent`` already.

    All leave before the first one enters, so a name that one gives up is free for another.
    """
    children = Store.entries[parent].children
    return nu.ForEachDo(
        Args.cells, lambda cell: nu.IfDo(children.contains(cell).not_(), leave(cell))
    )


def seat_all(parent: nu.Ref, at: nu.Ref) -> nu.Nu:
    """Put ``Args.cells`` side by side right after the child ``at`` of ``parent``. Moves ``at`` along."""
    return nu.ForEachDo(Args.cells, lambda cell: seat(cell, parent, at) >> at.set(cell))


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
        checks = nu.ForEachDo(Args.cells, lambda cell: checked(cell, parent, line))
        moved = leave_all(parent) >> seat_all(parent, at)
        if out is UNSET:
            return checks >> moved
        stays = Args.cells.contains
        detached = nu.ForEachDo(out, lambda id: nu.IfDo(stays(id).not_(), take_out(id)))
        return checks >> detached >> moved

    children = Store.entries[parent].children
    return nu.let(
        placed, parent=parent, at=staying(children, start(children)), line=up(parent).to_list()
    )


def _into(
    parent: nu.StrArg, cells: tuple[CellsArg, ...], start: Callable[[nu.Ref], nu.Nu], **more: object
) -> nu.Nu:
    """Place ``cells`` under ``parent``."""
    return kv.atomic(
        nu.let(Args, _place(Args.parent, start, **more), parent=known(parent), cells=taken(*cells))
    )


def _beside(
    cell: nu.StrArg, cells: tuple[CellsArg, ...], start: Callable[[nu.Ref], nu.Nu], **more: object
) -> nu.Nu:
    """Place ``cells`` under the parent of ``cell``."""
    placed = has_parent(Args.cell) >> _place(Store.indexes.parents[Args.cell], start, **more)
    return kv.atomic(nu.let(Args, placed, cell=known(cell), cells=taken(*cells)))


# --- the ops ---


def append(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Put cells into ``parent`` as its last children, side by side, in the order given.

    A cell that has a parent is moved, with all inside it. One given twice
    counts where it was given last. When one is inside another, both end up
    directly in ``parent``. All of this is the same wherever cells are placed.

    A cell that only changes its place among its siblings keeps its entry, and
    whoever watches it or its parent is told. One that is in its place already
    is left alone.

    Raises:
        Missing: No such parent, or one of ``cells`` is none.
        Exists: Two children of ``parent`` would have the same name.
        Refused: One of them is root, has no name, or ``parent`` is inside it.
    """
    return _into(parent, cells, lambda children: children.last(default=""))


def prepend(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Put cells into ``parent`` as its first children. Else as :func:`append`."""
    return _into(parent, cells, lambda children: "")


def before(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` right before ``cell``, which may be one of them.

    Raises:
        Missing: One of them is no cell.
        Exists: As :func:`append`.
        Refused: As :func:`append`, or ``cell`` has no parent.
    """
    return _beside(cell, cells, lambda children: child_before(children, Args.cell))


def after(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` right after ``cell``. Else as :func:`before`."""
    return _beside(cell, cells, lambda children: Args.cell)


def replace_with(cell: nu.StrArg, *cells: CellsArg) -> Change:
    """Put ``cells`` where ``cell`` is and detach that one, unless it is one of them.

    One of them can have its name. Raises as :func:`before`.
    """
    return _beside(
        cell,
        cells,
        lambda children: child_before(children, Args.cell),
        out=nu.List.of(Args.cell),
    )


def replace_children(parent: nu.StrArg, *cells: CellsArg) -> Change:
    """Make ``cells`` the children of ``parent``, and detach the ones it had. Raises as :func:`append`."""
    children = Store.entries[Args.parent].children
    return _into(parent, cells, lambda children: "", out=nu.list(children.keys()))


def detach(cell: CellsArg) -> Change:
    """Take a cell, or each of many, out from under its parent. It keeps its name and its subtree.

    A cell that has no parent is left as it is.

    Raises:
        Missing: No such cell.
        Refused: It is root.
    """
    return change_each(cell, lambda cell: not_root(cell, "detached") >> take_out(cell))


# --- one place, said in words ---


def place(
    first: nu.BoolArg | Unset, before: nu.StrArg | Unset, after: nu.StrArg | Unset
) -> dict[str, nu.Nu]:
    """Where an entry goes, as values for a ``let``: the one that was given, or none.

    Raises:
        TypeError: More than one is given.
    """
    siblings = {"before": before, "after": after}
    where = given(first=first)
    where |= {side: known(cell) for side, cell in siblings.items() if cell is not UNSET}
    if len(where) > 1:
        msg = f"a cell has one place, not both {' and '.join(where)}"
        raise TypeError(msg)
    return where


def spot(children: nu.Ref, where: Collection[str]) -> nu.Nu:
    """The child to go after, as ``where`` says: last when it is empty."""
    if "before" in where:
        return child_before(children, Args.before)
    if "after" in where:
        return Args.after
    last = children.last(default="")
    return nu.If(Args.first, "", last) if "first" in where else last


def side_fits(where: Collection[str], itself: Callable[[nu.Ref], nu.Nu] = lambda _: False) -> nu.Nu:
    """Refuse a ``before`` or ``after`` that is no child of ``Args.parent``, or is the cell ``itself``."""
    for name, side in (("before", Args.before), ("after", Args.after)):
        if name in where:
            is_child = Store.entries[Args.parent].children.contains(side)
            return nu.Ensure(
                is_child.and_(nu.Not(itself(side))),
                side,
                " is not another child of ",
                Args.parent,
                exc_cls=Refused,
            )
    return nu.Noop()


def attach(
    cell: nu.StrArg,
    parent: nu.StrArg,
    *,
    first: nu.BoolArg | Unset = UNSET,
    before: nu.StrArg | Unset = UNSET,
    after: nu.StrArg | Unset = UNSET,
) -> Change:
    """Put a cell under a parent, last unless told otherwise. A cell that has a parent is moved.

    Raises:
        Missing: No such cell, parent or sibling.
        Exists: A child of ``parent`` has its name.
        Refused: It is root, it has no name, ``parent`` is inside it, or
            ``before`` / ``after`` is not another child of ``parent``.
        TypeError: More than one place is given, at build.
    """
    where = place(first, before, after)
    fits = side_fits(where, itself=Args.cells.contains)
    placed = fits >> _place(Args.parent, lambda children: spot(children, where))
    return kv.atomic(nu.let(Args, placed, parent=known(parent), cells=taken(cell), **where))

"""New cells: ``make``, ``add`` and ``clone``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.cell.reach import CELLS, known
from nucell.errors import Refused
from nucell.store import Store, new_cell, new_cell_id
from nucell.tree.walk import Below

from .cell import mark
from .checks import Args, Slug, given
from .content import fill, fill_given
from .entry import child_before, seat
from .facts import write_attributes, write_class, write_name


if TYPE_CHECKING:
    from collections.abc import Collection

    from .checks import AttributeArg, Change


__all__ = ["add", "clone", "make"]


def _content(
    spec: nu.StrArg | Unset, version: nu.StrArg | Unset, args: nu.StrArg | Unset
) -> dict[str, nu.Nu]:
    """The content of a new cell, as values for a ``let``: all three, or none.

    Raises:
        TypeError: A spec without a version, or a version or args without a spec.
    """
    if (spec is UNSET) != (version is UNSET) or (spec is UNSET and args is not UNSET):
        msg = "a content is a spec and a version, and args only with them"
        raise TypeError(msg)
    if spec is UNSET:
        return {}
    return given(spec=spec, version=version, args="" if args is UNSET else args)


def _set_up(cell: nu.Ref, values: dict[str, nu.Nu]) -> nu.Nu:
    """Write the new ``cell`` with those of the ``values`` in ``Args`` that are about itself."""
    made = new_cell(cell)
    if "name" in values:
        made = made >> write_name(cell, Slug(Args.name))
    made = made >> mark(cell, values)
    return made >> fill_given(cell) if "spec" in values else made


def _where(
    first: nu.BoolArg | Unset, before: nu.StrArg | Unset, after: nu.StrArg | Unset
) -> dict[str, nu.Nu]:
    """Where a new cell goes, as values for a ``let``: the one that was given, or none.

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


def _spot(where: Collection[str]) -> nu.Nu:
    """The child of ``Args.parent`` to go after, as ``where`` says: the last when it is empty."""
    children = Store.cell_children[Args.parent].ids
    if "before" in where:
        return child_before(children, Args.before)
    if "after" in where:
        return Args.after
    last = children.last(default="")
    return nu.If(Args.first, "", last) if "first" in where else last


def _side_fits(where: Collection[str]) -> nu.Nu:
    """Refuse a ``before`` or ``after`` that is no child of ``Args.parent``."""
    for name, side in (("before", Args.before), ("after", Args.after)):
        if name in where:
            is_child = Store.cell_children[Args.parent].ids.contains(side)
            return nu.Ensure(is_child, side, " is not a child of ", Args.parent, exc_cls=Refused)
    return nu.Noop()


def make(
    name: nu.StrArg | Unset = UNSET,
    *,
    cls: nu.ListArg[str] | Unset = UNSET,
    attributes: nu.DictArg[str, AttributeArg] | Unset = UNSET,
    spec: nu.StrArg | Unset = UNSET,
    version: nu.StrArg | Unset = UNSET,
    args: nu.StrArg | Unset = UNSET,
    into: nu.Ref | Unset = UNSET,
) -> Change:
    """Make a new cell, a top. What is not given it doesn't have.

    Args:
        name: Its name. It needs one to be placed.
        cls: Its class, a list of slugs.
        attributes: Its attributes: a slug to a str, int, float or bool.
        spec: As in :meth:`.Cell.set_content`. Without it the cell has no content.
        version: As in :meth:`.Cell.set_content`. Needed with ``spec``.
        args: As in :meth:`.Cell.set_content`.
        into: A ref set to the new id.

    Raises:
        Exists: No free id was found.
        Refused: One of them is not what it has to be.
        TypeError: A spec without a version, or a version or args without a spec, at build.
    """
    values = given(name=name, classes=cls, attributes=attributes) | _content(spec, version, args)
    made = _set_up(Args.cell, values) >> Store.indexes.cells.tops.set_item(Args.cell, True)
    if into is not UNSET:
        made = made >> into.set(Args.cell)
    return kv.atomic(nu.let(Args, made, cell=new_cell_id(), **values))


def add(
    parent: nu.StrArg,
    name: nu.StrArg,
    *,
    first: nu.BoolArg | Unset = UNSET,
    before: nu.StrArg | Unset = UNSET,
    after: nu.StrArg | Unset = UNSET,
    cls: nu.ListArg[str] | Unset = UNSET,
    attributes: nu.DictArg[str, AttributeArg] | Unset = UNSET,
    spec: nu.StrArg | Unset = UNSET,
    version: nu.StrArg | Unset = UNSET,
    args: nu.StrArg | Unset = UNSET,
    into: nu.Ref | Unset = UNSET,
) -> Change:
    """Make a cell and place it, in one. Last, unless told otherwise.

    Args:
        parent: The cell to put it into. It may be a top itself.
        name: Its name.
        first: Put it before every other child.
        before: A child of ``parent`` to put it before.
        after: A child of ``parent`` to put it after.
        cls: As in :func:`make`.
        attributes: As in :func:`make`.
        spec: As in :func:`make`.
        version: As in :func:`make`.
        args: As in :func:`make`.
        into: A ref set to the new id.

    Raises:
        Missing: No such parent or sibling.
        Exists: A child of ``parent`` has the name.
        Refused: As :func:`make`, or ``before`` / ``after`` is not a child of ``parent``.
        TypeError: As :func:`make`, or more than one place is given.
    """
    values = given(name=name, classes=cls, attributes=attributes) | _content(spec, version, args)
    where = _where(first, before, after)
    placed = nu.let(lambda at: seat(Args.cell, Args.parent, at), at=_spot(where))
    added = _side_fits(where) >> _set_up(Args.cell, values) >> placed
    if into is not UNSET:
        added = added >> into.set(Args.cell)
    return kv.atomic(
        nu.let(Args, added, cell=new_cell_id(), parent=known(parent), **values, **where)
    )


class _Copies(nu.Shape):
    """What ``clone`` has made so far."""

    #: By the id of a cell: the id of its copy.
    ids = nu.DictRef.slot(str)


def _copy(cell: nu.Ref, new: nu.Ref) -> nu.Nu:
    """Write ``new`` with what ``cell`` has and holds. Not its name, where it is or what is inside."""
    held, content = Store.cells[cell], Store.cell_content[cell]
    return (
        new_cell(new)
        >> write_class(new, held.cls)
        >> write_attributes(new, held.attributes.extract())
        >> nu.IfDo(
            Store.cell_content.contains(cell),
            fill(new, content.spec, content.version, content.args),
        )
    )


def clone(
    cell: nu.StrArg,
    *,
    subtree: nu.BoolArg = False,
    name: nu.StrArg | Unset = UNSET,
    into: nu.Ref,
) -> Change:
    """Make a copy of a cell, a top, and with ``subtree`` of all inside it."""
    parents, copies = Store.indexes.cells.parent, _Copies.ids

    def copied(cell: nu.Ref, new: nu.Ref) -> nu.Nu:
        # A parent comes before what is inside it, so its copy is there.
        parent = copies[parents[cell]]
        last = Store.cell_children[parent].ids.last(default="")
        enter = nu.let(lambda parent, at: seat(new, parent, at), parent=parent, at=last)
        held = Store.cells[cell].name
        named = nu.IfDo(held.exists(), write_name(new, held))
        if name is not UNSET:
            named = nu.IfDo(cell == Args.cell, write_name(new, Slug(Args.name)), named)
        return (
            _copy(cell, new)
            >> named
            >> copies.set_item(cell, new)
            >> nu.IfDo(cell != Args.cell, enter, Store.indexes.cells.tops.set_item(new, True))
        )

    top = nu.List.of(Args.cell)
    cells = nu.If(Args.subtree, top + nu.Collect(Below(CELLS, Args.cell)), top)
    copy = copies[Args.cell]
    made = nu.ForEachDo(cells, lambda cell: nu.let(copied, cell=cell, new=new_cell_id()))
    values = given(subtree=subtree, name=name)
    return kv.atomic(
        nu.let(Args, nu.let(_Copies, made >> into.set(copy), ids={}), cell=known(cell), **values)
    )

"""A new cell, and changes of a cell itself: its name, its attributes and its class."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.errors import Refused
from nucell.store import Store, new_cell, new_id

from .checks import (
    Args,
    AttributeName,
    Attributes,
    AttributeValue,
    Slug,
    Slugs,
    change,
    change_each,
    free_name,
    take_name,
)


if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from nu.lang import NoneArg

    from .checks import AttributeArg, CellsArg, Change


__all__ = [
    "add_class",
    "del_attribute",
    "edit",
    "make",
    "mark",
    "remove_attribute",
    "remove_class",
    "set_attribute",
    "set_attributes",
    "set_class",
    "set_name",
    "toggle_class",
]


def mark(cell: nu.Ref, what: Collection[str]) -> nu.Nu:
    """Set the class and attributes of ``cell``, those of the two that are in ``what``."""
    held, writes = Store.cells[cell], nu.Noop()
    if "classes" in what:
        writes = writes >> held.cls.set(Slugs(Args.classes))
    if "attributes" in what:
        writes = writes >> held.attributes.set(Attributes(Args.attributes))
    return writes


def _rename(cell: nu.Ref, name: nu.Ref) -> nu.Nu:
    """Give ``cell`` another name, or none when ``name`` is ``None``. The same name writes nothing."""
    held, parents = Store.cells[cell], Store.indexes.parents
    placed, parent = parents.contains(cell), parents[cell]
    clear = (
        nu.Reject(placed, "cell ", cell, " has a parent and needs a name", exc_cls=Refused)
        >> held.name.erase()
    )
    change = (
        nu.IfDo(placed, free_name(cell, parent))
        >> held.name.set(Slug(name))
        >> nu.IfDo(placed, take_name(cell, parent))
    )
    return nu.IfDo(name != held.name.fallback(None), nu.IfDo(name.is_(None), clear, change))


def make(*, into: nu.Ref | Unset = UNSET) -> nu.Nu:
    """Make a new cell: detached, with no name, class or attributes.

    Args:
        into: A ref set to the new id.

    Raises:
        Exists: No free id was found.
    """
    made = new_cell(Args.cell) >> Store.indexes.detached.set_item(Args.cell, True)
    if into is not UNSET:
        made = made >> into.set(Args.cell)
    return kv.atomic(nu.let(Args, made, cell=new_id()))


# --- the name ---


def set_name(cell: nu.StrArg, name: nu.StrArg | NoneArg) -> Change:
    """Give a cell another name.

    Args:
        cell: The cell.
        name: The new name. ``None`` takes it away, from root or a cell with no parent.

    Raises:
        Missing: No such cell.
        Exists: A sibling has the name.
        Refused: Not a slug, or no name on a cell that has a parent.
    """
    return change(cell, _rename(Args.cell, Args.name), name=name)


# --- attributes ---


def set_attribute(cell: CellsArg, name: nu.StrArg, value: AttributeArg) -> Change:
    """Set one attribute of a cell, or of each of many, and leave the others alone.

    Args:
        cell: The cell, or many.
        name: The attribute, a slug.
        value: A str, int, float or bool.

    Raises:
        Missing: No such cell.
        Refused: ``name`` is not a slug, or is id, name or class, or ``value``
            is of another kind.
    """
    key, held = AttributeName(Args.name), AttributeValue(Args.value, Args.name)
    return change_each(
        cell,
        lambda cell: Store.cells[cell].attributes.set_item(key, held),
        name=name,
        value=value,
    )


def remove_attribute(cell: CellsArg, name: nu.StrArg) -> Change:
    """Remove one attribute of a cell, or of each of many. One without it is left as it is.

    Args:
        cell: The cell, or many.
        name: The attribute, a slug.

    Raises:
        Missing: No such cell.
        Refused: ``name`` is not a slug, or is id, name or class.
    """
    key = AttributeName(Args.name)
    return change_each(
        cell, lambda cell: Store.cells[cell].attributes.del_item(key, missing_ok=True), name=name
    )


def set_attributes(cell: nu.StrArg, attributes: nu.DictArg[str, AttributeArg]) -> Change:
    """Replace all attributes of a cell.

    Args:
        cell: The cell.
        attributes: A slug to a str, int, float or bool.

    Raises:
        Missing: No such cell.
        Refused: Not a dict, or one of them is refused as by :func:`set_attribute`.
    """
    return change(cell, mark(Args.cell, {"attributes"}), attributes=attributes)


# --- the class ---


def _with(held: nu.List, names: nu.List) -> nu.List:
    """``held`` and those of ``names`` that are not in it."""
    new = names.iter().filter(lambda name: held.contains(name).not_())
    return held + new.unique().to_list()


def _without(held: nu.List, names: nu.List) -> nu.List:
    """``held`` with none of ``names`` in it."""
    return held.iter().filter(lambda name: names.contains(name).not_()).to_list()


def _reclass(
    cells: CellsArg,
    names: tuple[nu.StrArg, ...],
    now: Callable[[nu.List, nu.List], nu.Nu],
    **args: object,
) -> nu.Nu:
    """Set the class of each cell to what ``now`` makes of the one it has and ``names``.

    One that stays as it is is not written.
    """

    def set_class(cell: nu.Ref) -> nu.Nu:
        held = Store.cells[cell].cls

        def changed(was: nu.Ref, names: nu.Ref) -> nu.Nu:
            new = now(nu.List(was), nu.List(names))
            return nu.let(lambda new: nu.IfDo(new != was, held.set(new)), new=new)

        return nu.let(changed, was=held, names=Slugs(Args.classes))

    return change_each(cells, set_class, classes=nu.List.of(*names), **args)


def add_class(cell: CellsArg, *names: nu.StrArg) -> Change:
    """Add names to the class of a cell, or of each of many. One that is there already stays.

    Raises:
        Missing: No such cell.
        Refused: A name is not a slug.
    """
    return _reclass(cell, names, _with)


def remove_class(cell: CellsArg, *names: nu.StrArg) -> Change:
    """Take names out of the class of a cell, or of each of many. One that is not there is fine.

    Raises:
        Missing: No such cell.
        Refused: A name is not a slug.
    """
    return _reclass(cell, names, _without)


def toggle_class(cell: CellsArg, name: nu.StrArg, on: nu.BoolArg | Unset = UNSET) -> Change:
    """Add a name to the class of a cell, or take it out when it is there.

    Args:
        cell: The cell, or many. Of many, each one is looked at by itself.
        name: The name, a slug.
        on: Whether it is to be there after. Decides instead of what is there.

    Raises:
        Missing: No such cell.
        Refused: ``name`` is not a slug.
    """

    def toggled(held: nu.List, names: nu.List) -> nu.Nu:
        add = held.contains(names[0]).not_() if on is UNSET else Args.on
        return nu.If(add, _with(held, names), _without(held, names))

    return _reclass(cell, (name,), toggled, on=on)


def set_class(cell: nu.StrArg, names: nu.ListArg[str]) -> Change:
    """Replace the class of a cell.

    Args:
        cell: The cell.
        names: The whole class, a list of slugs. Kept as it is given.

    Raises:
        Missing: No such cell.
        Refused: Not a list of slugs.
    """
    return change(cell, mark(Args.cell, {"classes"}), classes=names)


# --- the ways before these ---


def edit(
    cell: nu.StrArg,
    *,
    name: nu.StrArg | NoneArg | Unset = UNSET,
    cls: nu.ListArg[str] | Unset = UNSET,
    attributes: nu.DictArg[str, AttributeArg] | Unset = UNSET,
) -> Change:
    """Set the name, class or attributes of a cell. What is not given is left alone.

    Args:
        cell: The cell.
        name: The new name. ``None`` clears it, on root or a cell with no parent.
        cls: The whole class, a list of slugs.
        attributes: All attributes: a slug to a str, int, float or bool.

    Raises:
        Missing: No such cell.
        Exists: A sibling has the name.
        Refused: Not a slug, an attribute called id, name or class or with
            another kind of value, or no name on a cell that has a parent.
    """
    given = {"classes": cls, "attributes": attributes}
    changed = mark(Args.cell, {what for what, value in given.items() if value is not UNSET})
    if name is not UNSET:
        changed = _rename(Args.cell, Args.name) >> changed
    return change(cell, changed, name=name, **given)


def del_attribute(cell: nu.StrArg, name: nu.StrArg) -> Change:
    """The same as :func:`remove_attribute`."""
    return remove_attribute(cell, name)

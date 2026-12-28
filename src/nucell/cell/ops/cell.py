"""Changes of a cell itself: its name, its attributes and its class."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import UNSET, Unset
from nucell.errors import Refused
from nucell.store import Store

from .checks import (
    Args,
    AttributeName,
    Attributes,
    AttributeValue,
    Slug,
    Slugs,
    change,
    change_every,
    every,
    free_name,
    take_name,
)


if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from nu.lang import NoneArg

    from .checks import AttributeArg, CellsArg, Change


__all__ = [
    "add_class",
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
    held, parents = Store.cells[cell], Store.indexes.cells.parent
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


# --- the name ---


def set_name(cell: nu.StrArg, name: nu.StrArg | NoneArg) -> Change:
    """Give a cell another name, or none."""
    return change(cell, _rename(Args.cell, Args.name), name=name)


# --- attributes ---


def set_attribute(cell: CellsArg, name: nu.StrArg, value: AttributeArg) -> Change:
    """Set one attribute of a cell, or of each of many."""

    def write(key: nu.Ref, held: nu.Ref) -> nu.Nu:
        return every(lambda cell: Store.cells[cell].attributes.set_item(key, held))

    written = nu.let(
        write, key=AttributeName(Args.name), held=AttributeValue(Args.value, Args.name)
    )
    return change_every(cell, written, name=name, value=value)


def remove_attribute(cell: CellsArg, name: nu.StrArg) -> Change:
    """Remove one attribute of a cell, or of each of many."""

    def remove(key: nu.Ref) -> nu.Nu:
        return every(lambda cell: Store.cells[cell].attributes.del_item(key, missing_ok=True))

    return change_every(cell, nu.let(remove, key=AttributeName(Args.name)), name=name)


def set_attributes(cell: nu.StrArg, attributes: nu.DictArg[str, AttributeArg]) -> Change:
    """Replace all attributes of a cell."""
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

    def write(names: nu.Ref) -> nu.Nu:
        def one(cell: nu.Ref) -> nu.Nu:
            held = Store.cells[cell].cls

            def changed(was: nu.Ref) -> nu.Nu:
                new = now(nu.List(was), nu.List(names))
                return nu.let(lambda new: nu.IfDo(new != was, held.set(new)), new=new)

            return nu.let(changed, was=held)

        return every(one)

    written = nu.let(write, names=Slugs(Args.classes))
    return change_every(cells, written, classes=nu.List.of(*names), **args)


def add_class(cell: CellsArg, *names: nu.StrArg) -> Change:
    """Add names to the class of a cell, or of each of many."""
    return _reclass(cell, names, _with)


def remove_class(cell: CellsArg, *names: nu.StrArg) -> Change:
    """Take names out of the class of a cell, or of each of many."""
    return _reclass(cell, names, _without)


def toggle_class(cell: CellsArg, name: nu.StrArg, on: nu.BoolArg | Unset = UNSET) -> Change:
    """Add a name to the class of a cell, or take it out when it is there. Each of many by itself."""

    def toggled(held: nu.List, names: nu.List) -> nu.Nu:
        add = held.contains(names[0]).not_() if on is UNSET else Args.on
        return nu.If(add, _with(held, names), _without(held, names))

    return _reclass(cell, (name,), toggled, on=on)


def set_class(cell: nu.StrArg, names: nu.ListArg[str]) -> Change:
    """Replace the class of a cell."""
    return change(cell, mark(Args.cell, {"classes"}), classes=names)

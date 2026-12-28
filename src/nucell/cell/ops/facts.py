"""What a cell is: its name, its class and its attributes, each written along with its index.

Nothing else writes these three, so no index is ever behind. Rows that stay as
they are are not written. A new cell starts empty, and is written the same way.
"""

from __future__ import annotations

import nu
from nucell.store import Store


__all__ = [
    "drop_attribute",
    "drop_name",
    "write_attribute",
    "write_attributes",
    "write_class",
    "write_name",
]


def _same(was: object, now: object) -> bool:
    """Whether two values, or two dicts of them, are the same, also in type.

    3, 3.0 and True differ, and 0.0 and -0.0.
    """
    if type(was) is not type(now):
        return False
    if isinstance(now, dict):
        return was.keys() == now.keys() and all(_same(was[name], now[name]) for name in now)
    return repr(was) == repr(now) if isinstance(now, float) else was == now


_Same = nu.host(_same, name="Same")


def _list(by: nu.DictRef, cell: nu.Ref, was: nu.Nu, now: nu.Nu) -> nu.Nu:
    """List ``cell`` in ``by`` under the words of ``now``. It is there under those of ``was``."""

    def moved(was: nu.Ref, now: nu.Ref) -> nu.Nu:
        def only(these: nu.Ref, others: nu.Ref) -> nu.Iterator:
            words = nu.List(these).iter().unique()
            return words.filter(lambda word: nu.List(others).contains(word).not_())

        gone = nu.ForEachDo(only(was, now), lambda word: by[word].ids.del_item(cell))
        return gone >> nu.ForEachDo(only(now, was), lambda word: by[word].ids.set_item(cell, True))

    return nu.let(moved, was=was, now=now)


# --- the name ---


def write_name(cell: nu.Ref, name: nu.StrArg) -> nu.Nu:
    """Give ``cell`` a ``name`` that is not the one it has."""
    held, by_name = Store.cells[cell].name, Store.indexes.cells.by_name

    def written(new: nu.Ref) -> nu.Nu:
        leave = nu.IfDo(held.exists(), by_name[held].ids.del_item(cell))
        return leave >> held.set(new) >> by_name[new].ids.set_item(cell, True)

    return nu.let(written, new=name)


def drop_name(cell: nu.Ref) -> nu.Nu:
    """Take away the name ``cell`` has."""
    held = Store.cells[cell].name
    return Store.indexes.cells.by_name[held].ids.del_item(cell) >> held.erase()


# --- the class ---


def write_class(cell: nu.Ref, names: nu.ListArg[str]) -> nu.Nu:
    """Set the whole class of ``cell``."""
    held, by_class = Store.cells[cell].cls, Store.indexes.cells.by_class

    def written(was: nu.Ref, now: nu.Ref) -> nu.Nu:
        return nu.IfDo(now != was, held.set(now) >> _list(by_class, cell, was, now))

    return nu.let(written, was=held, now=names)


# --- the attributes ---


def write_attributes(cell: nu.Ref, attributes: nu.DictArg[str, object]) -> nu.Nu:
    """Set all attributes of ``cell``: the ones not in ``attributes`` go."""
    held, by_attribute = Store.cells[cell].attributes, Store.indexes.cells.by_attribute

    def written(was: nu.Ref, now: nu.Ref) -> nu.Nu:
        names, new = nu.list(nu.Dict(was).keys()), nu.list(nu.Dict(now).keys())
        return nu.IfDo(
            nu.Not(_Same(was, now)), held.set(now) >> _list(by_attribute, cell, names, new)
        )

    return nu.let(written, was=held.extract(), now=attributes)


def write_attribute(cell: nu.Ref, name: nu.Ref, value: nu.Ref) -> nu.Nu:
    """Set one attribute of ``cell``."""
    held = Store.cells[cell].attributes
    enter = Store.indexes.cells.by_attribute[name].ids.set_item(cell, True)
    write = nu.IfDo(held.contains(name).not_(), enter) >> held.set_item(name, value)
    return nu.IfDo(nu.Not(_Same(held[name], value)), write)


def drop_attribute(cell: nu.Ref, name: nu.Ref) -> nu.Nu:
    """Remove one attribute of ``cell``, when it has it."""
    held = Store.cells[cell].attributes
    leave = Store.indexes.cells.by_attribute[name].ids.del_item(cell)
    return nu.IfDo(held.contains(name), held.del_item(name) >> leave)

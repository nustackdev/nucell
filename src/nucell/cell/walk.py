"""From an id or a path to a cell, and from a cell to the ones around it.

All take ids, and a NULL or an id that is no cell has nothing around it. A step
to one cell yields its id or NULL. A walk to many is a stream of ids that reads
as it is pulled. None opens a snapshot of its own: put ``kv.atomic`` around it.

A walk is a term over the refs of the store. Only what follows a path, and
:class:`Below`, are Python over the stored views. So there are two ways up:
:func:`up` is the walk, a term, and :func:`climb` is for :func:`path_to`, which
is Python anyway, as its NULL says why there is no path.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.itertools as it
from nu.lang import Cardinality, Null, StreamQuery, cardinality_of, is_null
from nucell.errors import Missing
from nucell.lang.path import UP, parse_path
from nucell.store import ROOT, Store


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

    from nu.lang.runtime import Runtime


__all__ = [
    "Below",
    "Walk",
    "ancestors",
    "below",
    "children",
    "climb",
    "contains",
    "each_of",
    "first_child",
    "follow",
    "gather",
    "is_before",
    "is_top",
    "known",
    "last_child",
    "look_up",
    "next",
    "next_all",
    "path_to",
    "previous",
    "previous_all",
    "siblings",
    "top",
    "up",
]


# --- to one cell, by its id or by a path ---


def climb(cell: str | Null, parents: Mapping) -> Iterator[str]:
    """``cell``, its parent, and so on up. Nothing when it is NULL."""
    at = None if is_null(cell) else cell
    while at is not None:
        yield at
        at = parents.get(at)


@nu.host
def _LookUp(id: str | Null, cells: Mapping) -> str | Null:  # noqa: N802
    return id if is_null(id) or id in cells else Null(str(id))


@nu.host
def _Known(cell: str | Null, cells: Mapping) -> str:  # noqa: N802
    if is_null(cell):
        msg = f"no cell {cell.hint or repr(cell)}"
        raise Missing(msg)
    if cell not in cells:
        msg = f"no cell {cell}"
        raise Missing(msg)
    return cell


@nu.host
def _Follow(  # noqa: N802
    path: str | Null, start: str | Null, parents: Mapping, names: Mapping
) -> str | Null:
    if is_null(path):
        return Null(f"at the path {path!r}")
    parsed = parse_path(path)
    at = ROOT if parsed.absolute else start
    if is_null(at):
        return at
    for step in parsed.steps:
        there = parents.get(at) if step == UP else names[at]["ids"].get(step)
        if there is None:
            return Null(f"at {path}: no {step} in {at}")
        at = there
    return at


@nu.host
def _PathTo(cell: str | Null, cells: Mapping, parents: Mapping) -> str | Null:  # noqa: N802
    if is_null(cell):
        return cell
    *line, top = climb(cell, parents)
    if top != ROOT:
        return Null(f"{cell}, which is not under root and has no path")
    return "/" + "/".join(cells[id]["name"] for id in reversed(line))


def look_up(id: nu.StrArg) -> nu.Nu:
    """``id`` when it is a cell, else a NULL that names it."""
    return _LookUp(id, Store.cells)


def known(cell: nu.StrArg) -> nu.Nu:
    """The id of ``cell``, for what needs one.

    Raises:
        Missing: It is NULL, a ``Cell`` that leads nowhere, or an id that is no cell.
    """
    return _Known(cell, Store.cells)


def follow(path: nu.StrArg, start: nu.StrArg) -> nu.Nu:
    """The id ``path`` leads to from ``start``, else a NULL that says which step led nowhere."""
    return _Follow(path, start, Store.indexes.cells.parent, Store.indexes.cells.child)


def path_to(cell: nu.StrArg) -> nu.Nu:
    """The path that leads to ``cell`` from the root, NULL when it is not under root."""
    return _PathTo(cell, Store.cells, Store.indexes.cells.parent)


# --- up ---


def up(cell: nu.StrArg) -> nu.Iterator:
    """``cell``, its parent, and so on. The top is the last."""
    parents = Store.indexes.cells.parent
    line = it.accumulate(it.repeat(cell), lambda at, _: parents[at])
    return it.takewhile(lambda at: at.is_null().not_(), line)


def ancestors(cell: nu.StrArg) -> nu.Iterator:
    """The ones above ``cell``: its parent first, the top last."""
    return it.islice(up(cell), 1, None)


def top(cell: nu.StrArg) -> nu.Nu:
    """The last one on the way up from ``cell``, itself when it has no parent."""
    return up(cell).last(nu.NullForm())


def is_top(cell: nu.StrArg) -> nu.Bool:
    """Whether ``cell`` has no parent. Not when it is not there."""

    def body(me: nu.Ref) -> nu.Nu:
        placed = Store.indexes.cells.parent.contains(me)
        return nu.And(Store.cell_children.contains(me), placed.not_())

    return nu.Bool(nu.let(body, me=nu.Fallback(cell, "")))


# --- beside and directly inside ---


def _row(rows: nu.DictRef, cell: nu.StrArg, read: Callable[[nu.Ref], nu.Nu]) -> nu.Iterator:
    """The ids that ``read`` finds for ``cell``. None when it is no key of ``rows``."""

    def body(me: nu.Ref) -> nu.Nu:
        return nu.Iter(nu.If(rows.contains(me), read(me), []))

    return nu.Iterator(nu.let(body, me=nu.Fallback(cell, "")))


def _inside(cell: nu.StrArg, read: Callable[[nu.DictRef], nu.Nu]) -> nu.Iterator:
    """The ids that ``read`` finds among the children of ``cell``."""
    return _row(Store.cell_children, cell, lambda me: read(Store.cell_children[me].ids))


def _beside(cell: nu.StrArg, read: Callable[[nu.DictRef, nu.Ref], nu.Nu]) -> nu.Iterator:
    """The ids that ``read`` finds among the children of its parent, ``cell`` being one of them."""
    parents = Store.indexes.cells.parent
    return _row(parents, cell, lambda me: read(Store.cell_children[parents[me]].ids, me))


def children(cell: nu.StrArg) -> nu.Iterator:
    """The ones directly inside ``cell``, in order."""
    return _inside(cell, lambda row: row.keys())


def first_child(cell: nu.StrArg) -> nu.Nu:
    """The first one directly inside ``cell``."""
    return _inside(cell, lambda row: row.keys(limit=1)).first(nu.NullForm())


def last_child(cell: nu.StrArg) -> nu.Nu:
    """The last one directly inside ``cell``."""
    return _inside(cell, lambda row: row.reversed_keys(limit=1)).first(nu.NullForm())


def siblings(cell: nu.StrArg) -> nu.Iterator:
    """The other children of its parent, in order."""

    def body(me: nu.Ref) -> nu.Nu:
        return _beside(me, lambda row, _: row.keys()).filter(lambda id: id != me)

    return nu.Iterator(nu.let(body, me=nu.Fallback(cell, "")))


def next_all(cell: nu.StrArg) -> nu.Iterator:
    """The siblings after ``cell``, in order. Their ids are read in one go."""
    return _beside(cell, lambda row, me: row.keys(after=me))


def next(cell: nu.StrArg) -> nu.Nu:
    """The sibling right after ``cell``."""
    return _beside(cell, lambda row, me: row.keys(after=me, limit=1)).first(nu.NullForm())


def previous_all(cell: nu.StrArg) -> nu.Iterator:
    """The siblings before ``cell``, the nearest first. Their ids are read in one go."""
    return _beside(cell, lambda row, me: row.reversed_keys(before=me))


def previous(cell: nu.StrArg) -> nu.Nu:
    """The sibling right before ``cell``."""
    return _beside(cell, lambda row, me: row.reversed_keys(before=me, limit=1)).first(nu.NullForm())


# --- down ---


def below(cell: str, children: Mapping, depth: int | None = None) -> Iterator[str]:
    """The cells inside ``cell``, each before what is inside it. ``depth``: how many levels at most."""
    # One level each: the children still to visit.
    levels = [iter(children[cell]["ids"])]
    while levels:
        for child in levels[-1]:
            yield child
            if depth is None or len(levels) < depth:
                levels.append(iter(children[child]["ids"]))
                break
        else:
            levels.pop()


class Walk(StreamQuery):
    """A walk written in Python. ``_open`` starts it, from what its children yield."""

    @staticmethod
    def _open(*values: object) -> Iterator[str]:
        raise NotImplementedError

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        def thunk(rt: Runtime) -> Iterator[str]:
            return self._open(*[child(rt) for child in children])

        return thunk

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        async def athunk(rt: Runtime) -> Iterator[str]:
            return self._open(*[await child(rt) for child in children])

        return athunk


class Below(Walk):
    """All cells inside one, in tree order: each before what is inside it.

    Args:
        cell: The id to start from. Nothing is found when it is NULL or no cell.

    Yields:
        Ids, one at a time: nothing is read ahead of the pull.
    """

    def __init__(self, cell: nu.StrArg) -> None:
        super().__init__(cell, Store.cell_children)

    @staticmethod
    def _open(cell: str | Null, children: Mapping) -> Iterator[str]:
        return iter(()) if is_null(cell) or cell not in children else below(cell, children)


# --- two cells ---


def contains(cell: nu.StrArg, other: nu.StrArg) -> nu.Bool:
    """Whether ``other`` is ``cell`` or inside it. Not when one of them is not there."""

    def body(me: nu.Ref) -> nu.Nu:
        # Nothing is stored under "", which is what a cell that is not there reads as here.
        return nu.And(me != "", up(other).map(lambda at: at == me).any())

    return nu.Bool(nu.let(body, me=nu.Fallback(cell, "")))


def is_before(cell: nu.StrArg, other: nu.StrArg) -> nu.Bool:
    """Whether ``cell`` comes before ``other`` in tree order. Not when no tree has both.

    The lines from the top down to each are the same up to where they part. There
    the order of two siblings decides. When they never part, the shorter one is first.
    """

    def body(mine: nu.Ref, others: nu.Ref) -> nu.Nu:
        parted = nu.Iterator(nu.Zip(mine, others)).filter(lambda two: two[0] != two[1])
        shorter = nu.And(mine.len() > 0, mine.len() < others.len())
        return parted.map(
            lambda two: next_all(two[0]).map(lambda after: after == two[1]).any()
        ).first(shorter)

    def line(of: nu.StrArg) -> nu.List:
        return up(of).reversed().to_list()

    return nu.Bool(nu.let(body, mine=line(cell), others=line(other)))


# --- many ---


@nu.host
def _Several(cells: object) -> Iterable:  # noqa: N802
    """``cells``, in a list when it is one, or NULL."""
    one = is_null(cells) or isinstance(cells, str) or not hasattr(type(cells), "__iter__")
    return [cells] if one else cells


def each_of(*cells: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> nu.Iterator:
    """All that is in ``cells``, one after the other: each is an id, a list or a stream of them."""
    streams = (
        given if cardinality_of(given) is Cardinality.STREAM else _Several(given) for given in cells
    )
    return it.chain(*streams)


def gather(*cells: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> nu.Iterator:
    """The ids in ``cells``, each once, without those that are no cell."""
    there = each_of(*cells).filter(lambda id: Store.cells.contains(nu.Fallback(id, "")))
    return there.unique()

"""From an id to the ones around it, in any forest.

Each takes the :class:`Rows` it reads and ids. A NULL or an id that is not there
has nothing around it. A step to one yields its id or NULL. A walk to many is a
stream of ids that reads as it is pulled. None opens a snapshot of its own: put
``kv.atomic`` around it.

A walk is a term over the refs of the store. Only :class:`Ids` and :class:`Below` are
Python over the stored views.

The ids that an index lists are read the same way as children: a row that was
never written reads as empty, and can be watched already.
"""

from __future__ import annotations

from functools import partial
from operator import itemgetter
from typing import TYPE_CHECKING, NamedTuple, TypeAlias

import nu
import nustd.itertools as it
import nustd.kv as kv
from nu.lang import UNSET, Cardinality, Null, StreamQuery, cardinality_of, is_null
from nucell.errors import Missing


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

    from nu.lang import NoneArg, Unset
    from nu.lang.runtime import Runtime


__all__ = [
    "AfterArg",
    "Below",
    "Ids",
    "Rows",
    "ancestors",
    "contains",
    "each_of",
    "first_child",
    "gather",
    "given",
    "is_before",
    "is_top",
    "known",
    "last",
    "last_child",
    "listed",
    "look_up",
    "next",
    "next_all",
    "on_ids_change",
    "parent",
    "previous",
    "previous_all",
    "siblings",
    "top",
    "tops",
    "up",
]


#: The one to go on after. ``None`` for the start.
AfterArg: TypeAlias = "nu.StrArg | NoneArg | Unset"


class Rows(NamedTuple):
    """Where one forest is stored. All are by id."""

    #: What an error calls one of them.
    what: str
    #: Themselves. Whatever has a record is there.
    records: nu.DictRef
    #: Their children, ``ids`` in order. Each has a row, also one with none.
    children: nu.DictRef
    #: The id of their parent. A top has none.
    parent: nu.DictRef
    #: The tops themselves.
    tops: nu.DictRef


# --- by id ---


@nu.host
def _LookUp(id: str | Null, records: Mapping) -> str | Null:  # noqa: N802
    return id if is_null(id) or id in records else Null(str(id))


def _given(value: str | Null, what: str) -> str:
    if is_null(value):
        msg = f"no {what} {value.hint or repr(value)}"
        raise Missing(msg)
    return value


_Given = nu.host(_given, name="Given")


@nu.host
def _Known(id: str | Null, records: Mapping, what: str) -> str:  # noqa: N802
    if _given(id, what) not in records:
        msg = f"no {what} {id}"
        raise Missing(msg)
    return id


def look_up(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """``id`` when it is there, else a NULL that names it."""
    return _LookUp(id, rows.records)


def known(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """``id``, for what needs one that is there.

    Raises:
        Missing: It is not, or is NULL.
    """
    return _Known(id, rows.records, rows.what)


def given(value: nu.StrArg, what: str) -> nu.Nu:
    """``value``, for what needs one, whether anything has it or not. ``what`` it is, for the error.

    Raises:
        Missing: It is NULL.
    """
    return _Given(value, what)


# --- up ---


@nu.host
def _Parent(id: str | Null, parents: Mapping) -> str | Null:  # noqa: N802
    if is_null(id):
        return id
    return parents.get(id, Null(f"above {id}, which has no parent"))


def parent(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The one that ``id`` is directly inside, else a NULL that says why there is none."""
    return _Parent(id, rows.parent)


def up(rows: Rows, id: nu.StrArg) -> nu.Iterator:
    """``id``, its parent, and so on. The top is the last."""
    line = it.accumulate(it.repeat(id), lambda at, _: rows.parent[at])
    return it.takewhile(lambda at: at.is_null().not_(), line)


def ancestors(rows: Rows, id: nu.StrArg) -> nu.Iterator:
    """The ones above ``id``: its parent first, the top last."""
    return it.islice(up(rows, id), 1, None)


def top(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The last one on the way up from ``id``, itself when it has no parent."""
    return up(rows, id).last(nu.NullForm())


def is_top(rows: Rows, id: nu.StrArg) -> nu.Bool:
    """Whether ``id`` has no parent. Not when it is not there."""
    return rows.tops.contains(nu.Fallback(id, ""))


# --- in a row of ids ---


def _row(by: Mapping, word: str | Null) -> Mapping | Null:
    return by[word]["ids"] if not is_null(word) and word in by else Null("a row never written")


_Row = nu.host(_row, name="Row")


def _ids(
    ids: Mapping | Null, what: str, reverse: bool, after: str | Null | None = None
) -> Iterator[str]:
    if is_null(ids):
        return iter(())
    if after is not None:
        _given(after, what)
    try:
        return iter(ids.reversed_keys(before=after) if reverse else ids.keys(after=after))
    except KeyError:
        msg = f"no {what} {after} among these, to go on after"
        raise Missing(msg) from None


class Ids(StreamQuery):
    """The ids of one row of the store, in its order.

    Args:
        ids: The row. Nothing is found when it is NULL.
        what: What an error calls one of them.
        reverse: Whether the last comes first.
        after: The one to start past, in the direction they come. ``None`` for the start.
            Where the order is by id, it need not be there any more.

    Yields:
        Ids, one at a time: it starts right there and reads nothing ahead of the pull.

    Raises:
        Missing: ``after`` is not in the row, or reads NULL.
    """

    def __init__(
        self,
        ids: nu.Nu,
        what: nu.StrArg,
        reverse: nu.BoolArg = False,
        after: AfterArg = UNSET,
    ) -> None:
        super().__init__(ids, what, reverse, *(() if after is UNSET else (after,)))

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        def thunk(rt: Runtime) -> Iterator[str]:
            return _ids(*[child(rt) for child in children])

        return thunk

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        async def athunk(rt: Runtime) -> Iterator[str]:
            return _ids(*[await child(rt) for child in children])

        return athunk


def tops(rows: Rows, *, after: AfterArg = UNSET, reverse: nu.BoolArg = False) -> Ids:
    """The ones with no parent."""
    return Ids(rows.tops, rows.what, reverse, after)


def listed(
    rows: Rows,
    by: nu.DictRef,
    word: nu.StrArg,
    *,
    after: AfterArg = UNSET,
    reverse: nu.BoolArg = False,
) -> Ids:
    """The ids that ``by`` has under ``word``. None when it is NULL, or was never used."""
    return Ids(_Row(by, word), rows.what, reverse, after)


def last(ids: nu.Nu) -> nu.Nu:
    """The last of a stream of ids. Reads no other when it is all of one row, else it reads them all."""
    if isinstance(ids, Ids) and len(nu.tree.children(ids)) == 3:  # with no after
        row, what, reverse = nu.tree.children(ids)
        return nu.First(Ids(row, what, nu.Not(reverse)), nu.NullForm())
    return nu.Last(ids, nu.NullForm())


def on_ids_change(ids: nu.DictRef) -> nu.Nu[str]:
    """Told of each that comes into ``ids``, goes out of it or gets another place in it."""
    return kv.atomic(ids.on_children_change(emit=itemgetter(-1)))


# --- beside and directly inside ---


def _beside(
    rows: Rows, id: nu.StrArg, read: Callable[[Callable[..., Ids], nu.Ref], nu.Nu]
) -> nu.Iterator:
    """What ``read`` takes of the children of its parent, given how to read them and ``id``."""

    def body(me: nu.Ref) -> nu.Nu:
        return read(partial(listed, rows, rows.children, parent(rows, me)), me)

    return nu.Iterator(nu.let(body, me=nu.Fallback(id, "")))


def first_child(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The first one directly inside ``id``."""
    return nu.First(listed(rows, rows.children, id), nu.NullForm())


def last_child(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The last one directly inside ``id``."""
    return last(listed(rows, rows.children, id))


def siblings(rows: Rows, id: nu.StrArg) -> nu.Iterator:
    """The other children of its parent, in order."""
    return _beside(rows, id, lambda row, me: nu.Filter(row(), lambda other: other != me))


def next_all(rows: Rows, id: nu.StrArg) -> nu.Iterator:
    """The siblings after ``id``, in order."""
    return _beside(rows, id, lambda row, me: row(after=me))


def next(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The sibling right after ``id``."""
    return next_all(rows, id).first(nu.NullForm())


def previous_all(rows: Rows, id: nu.StrArg) -> nu.Iterator:
    """The siblings before ``id``, the nearest first."""
    return _beside(rows, id, lambda row, me: row(after=me, reverse=True))


def previous(rows: Rows, id: nu.StrArg) -> nu.Nu:
    """The sibling right before ``id``."""
    return previous_all(rows, id).first(nu.NullForm())


# --- down ---


def _below(id: str | Null, children: Mapping, depth: int | Null | None) -> Iterator[str]:
    if is_null(id) or is_null(depth) or id not in children:
        return
    # One level each: the children still to visit.
    levels = [iter(children[id]["ids"])] if depth is None or depth > 0 else []
    while levels:
        for child in levels[-1]:
            yield child
            if depth is None or len(levels) < depth:
                levels.append(iter(children[child]["ids"]))
                break
        else:
            levels.pop()


class Below(StreamQuery):
    """All inside one, in tree order: each before what is inside it.

    Args:
        rows: The forest.
        id: The one to start from. Nothing is found when it is NULL or not there.
        depth: How many levels to go down at most, 1 for the ones directly inside.
            ``None`` for all, and nothing is found below 1, or when it is NULL.

    Yields:
        Ids, one at a time: nothing is read ahead of the pull.
    """

    def __init__(self, rows: Rows, id: nu.StrArg, depth: nu.IntArg | NoneArg = None) -> None:
        super().__init__(id, rows.children, depth)

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        def thunk(rt: Runtime) -> Iterator[str]:
            return _below(*[child(rt) for child in children])

        return thunk

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        async def athunk(rt: Runtime) -> Iterator[str]:
            return _below(*[await child(rt) for child in children])

        return athunk


# --- two of them ---


def contains(rows: Rows, id: nu.StrArg, other: nu.StrArg) -> nu.Bool:
    """Whether ``other`` is ``id`` or inside it. Not when one of them is not there."""

    def body(me: nu.Ref) -> nu.Nu:
        # Nothing is stored under "", which is what one that is not there reads as here.
        return nu.And(me != "", up(rows, other).map(lambda at: at == me).any())

    return nu.Bool(nu.let(body, me=nu.Fallback(id, "")))


def is_before(rows: Rows, id: nu.StrArg, other: nu.StrArg) -> nu.Bool:
    """Whether ``id`` comes before ``other`` in tree order. Not when no tree has both.

    The lines from the top down to each are the same up to where they part. There
    the order of two siblings decides. When they never part, the shorter one is first.
    """

    def body(mine: nu.Ref, others: nu.Ref) -> nu.Nu:
        parted = nu.Iterator(nu.Zip(mine, others)).filter(lambda two: two[0] != two[1])
        shorter = nu.And(mine.len() > 0, mine.len() < others.len())
        return parted.map(
            lambda two: next_all(rows, two[0]).map(lambda after: after == two[1]).any()
        ).first(shorter)

    def line(of: nu.StrArg) -> nu.List:
        return up(rows, of).reversed().to_list()

    return nu.Bool(nu.let(body, mine=line(id), others=line(other)))


# --- many ---


@nu.host
def _Several(ids: object) -> Iterable:  # noqa: N802
    """``ids``, in a list when it is one, or NULL."""
    one = is_null(ids) or isinstance(ids, str) or not hasattr(type(ids), "__iter__")
    return [ids] if one else ids


def each_of(*ids: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> nu.Iterator:
    """All that is in ``ids``, one after the other: each is an id, a list or a stream of them."""
    streams = (
        given if cardinality_of(given) is Cardinality.STREAM else _Several(given) for given in ids
    )
    return it.chain(*streams)


def gather(rows: Rows, *ids: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> nu.Iterator:
    """The ones in ``ids``, each once, without those that are not there."""
    there = each_of(*ids).filter(lambda id: rows.records.contains(nu.Fallback(id, "")))
    return there.unique()

"""Using a selector on the store: which cells it finds, and whether one matches.

A selector is always read against the whole tree a cell is in. Where it is used
from says where to look, and what ``:scope`` is, nothing else. So
:class:`Find` is a walk down that keeps what matches, by the same
:class:`Reader` that :func:`matches` and :func:`closest` use, and the rules of
a run.
"""

from __future__ import annotations

import operator
from functools import cached_property, lru_cache
from typing import TYPE_CHECKING

import nu
from nu.lang import Null, StreamQuery, is_null
from nucell.lang.selector import Group, Holds, Word, parse_selector
from nucell.store import Store


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from nu.lang.runtime import Runtime
    from nucell.lang.selector import Line, Part, Selector, Test


__all__ = ["Find", "Reader", "closest", "matches", "reader"]


#: How much of each kind a :class:`Reader` keeps at hand.
KEPT = 4096

_COMPARE = {
    "=": operator.eq,
    "^=": str.startswith,
    "$=": str.endswith,
    "*=": operator.contains,
}


def _as_text(value: str | float | bool) -> str | None:
    """An attribute value as a selector writes it. ``None`` for an int too long for Python to write."""
    if isinstance(value, bool):
        return "true" if value else "false"
    try:
        return str(value)
    except ValueError:
        return None


class _Texts(dict):
    """What one cell has, by the name a test asks for: a list of texts, empty when it has none.

    Each is read when it is first asked for, and once.
    """

    def __init__(self, id: str, cells: Mapping) -> None:
        super().__init__(id=(id,))
        self._id, self._cells = id, cells

    @cached_property
    def _cell(self) -> Mapping:
        return self._cells[self._id]

    @cached_property
    def _attributes(self) -> Mapping:
        return self._cell["attributes"]

    def __missing__(self, name: str) -> Sequence[str | None]:
        if name == "class":
            texts = self._cell["cls"]
        else:
            value = self._cell.get("name") if name == "name" else self._attributes.get(name)
            texts = () if value is None else (_as_text(value),)
        self[name] = texts
        return texts


def _walk(
    starts: Iterable[str], near: Callable[[str], Iterable[str]], depth: int | None = None
) -> Iterator[str]:
    """The cells ``near`` leads to from ``starts``, then on from each of them, each once.

    What is reached from a cell comes right after it. ``depth`` is how many
    steps to go at most, ``None`` for all the way.
    """
    seen = set()
    for start in starts:
        levels = [iter(near(start))]
        while levels:
            id = next(levels[-1], None)
            if id is None:
                levels.pop()
            elif id not in seen:  # Else the walk went on from there already.
                seen.add(id)
                yield id
                if depth is None or len(levels) < depth:
                    levels.append(iter(near(id)))


class Reader:
    """The tree as a selector looks at it.

    Args:
        cells: The stored cells, by id.
        entries: By id: what is directly inside, in order.
        parents: By id: the parent.

    What was read is kept at hand for a while, so use one for one read. It can
    be of many cells, one after the other: each says what ``:scope`` is.
    """

    def __init__(self, cells: Mapping, entries: Mapping, parents: Mapping) -> None:
        self._scope, self._entries = None, entries
        keep = lru_cache(KEPT)
        self._texts = keep(lambda id: _Texts(id, cells))
        self._parent = keep(parents.get)
        self._row = keep(self._row)
        self._has = keep(self._has)
        # Where a join leads: from a part to the one before it, and the other way.
        self._back = {" ": self._above, ">": self._above, "+": self._before, "~": self._before}
        self._on = {" ": self._inside, ">": self._inside, "+": self._after, "~": self._after}

    def matches(self, id: str, selector: Selector) -> bool:
        """Whether the cell is what ``selector`` describes. It is ``:scope`` itself."""
        self._start(id)
        return self._fits(id, selector)

    def closest(self, id: str, selector: Selector) -> str | None:
        """The first that fits of the cell, which is ``:scope``, its parent, and so on up."""
        self._start(id)
        while not self._fits(id, selector):
            above = self._above(id)
            if not above:
                return None
            (id,) = above
        return id

    def below(self, id: str, selector: Selector) -> Iterator[str]:
        """The cells inside the cell, which is ``:scope``, that fit, in tree order.

        Nothing else can be asked for before all are taken.
        """
        self._start(id)
        depth = _depth(selector)
        inside = () if depth == 0 else _walk([id], self._inside, depth)
        return (id for id in inside if self._fits(id, selector))

    def _start(self, scope: str) -> None:
        """Make the cell ``:scope``. What was found out with another one is not kept."""
        if scope != self._scope:
            self._scope = scope
            self._has.cache_clear()

    def _fits(self, id: str, selector: Selector) -> bool:
        return any(self._ends(id, line) for line in selector.lines)

    # --- one step ---

    def _above(self, id: str) -> Sequence[str]:
        parent = self._parent(id)
        return () if parent is None else (parent,)

    def _inside(self, id: str) -> Iterable[str]:
        return self._entries[id]["children"]

    def _before(self, id: str) -> Sequence[str]:
        return self._beside(id)[0]

    def _after(self, id: str) -> Sequence[str]:
        return self._beside(id)[1]

    def _beside(self, id: str) -> tuple[Sequence[str], Sequence[str]]:
        """The sibling right before it and the one right after, if any."""
        parent = self._parent(id)
        return ((), ()) if parent is None else self._row(parent)[id]

    def _row(self, parent: str) -> Mapping[str, tuple[Sequence[str], Sequence[str]]]:
        """By child of ``parent``: what is beside it."""
        ids = list(self._inside(parent))
        return {id: (ids[max(n - 1, 0) : n], ids[n + 1 : n + 2]) for n, id in enumerate(ids)}

    # --- one line ---

    def _ends(self, id: str, line: Line) -> bool:
        """Whether the cell is the last part of ``line``, with the others where they have to be."""
        *before, last = line
        if not self._is(id, last):
            return False
        found = [id]
        for part in reversed(before):
            found = self._joined(found, self._back, last.join, part)
            last = part
        return any(True for _ in found)

    def _starts(self, id: str, line: Line) -> bool:
        """Whether ``line`` leads anywhere from the cell. Its first part is joined to that."""
        found = [id]
        for part in line:
            found = self._joined(found, self._on, part.join, part)
        return any(True for _ in found)

    def _joined(self, ids: Iterable[str], near: Mapping, join: str, part: Part) -> Iterator[str]:
        """The cells that are ``part`` and where ``join`` leads to from one of ``ids``."""
        there = _walk(ids, near[join], None if join in " ~" else 1)
        return (id for id in there if self._is(id, part))

    # --- one cell ---

    def _is(self, id: str, part: Part) -> bool:
        return all(self._passes(id, test) for test in part.tests)

    def _passes(self, id: str, test: Test) -> bool:
        match test:
            case Holds():
                return self._holds(id, test)
            case Group("is", selector):
                return self._fits(id, selector)
            case Group("not", selector):
                return not self._fits(id, selector)
            case Group("has", selector):
                return self._has(id, selector)
            case Word("scope"):
                return id == self._scope
            case Word("root"):
                return not self._above(id)
            case Word("empty"):
                return next(iter(self._inside(id)), None) is None
            case Word("first-child"):
                return not self._before(id)
            case Word("last-child"):
                return not self._after(id)
        raise NotImplementedError(test)

    def _holds(self, id: str, test: Holds) -> bool:
        texts = self._texts(id)[test.name]
        if not test.sign:
            return bool(texts)
        if not test.value and test.sign != "=":
            return False  # Every text starts with nothing. That says nothing about the cell.
        compare = _COMPARE[test.sign]
        return any(text is not None and compare(text, test.value) for text in texts)

    def _has(self, id: str, selector: Selector) -> bool:
        return any(self._starts(id, line) for line in selector.lines)


def _depth(selector: Selector) -> int | None:
    """How many levels below ``:scope`` a cell that fits can be at most. ``None``: any number."""
    depths = [_depth_of(line) for line in selector.lines]
    return None if None in depths else max(depths)


def _depth_of(line: Line) -> int | None:
    """Known when a part is ``:scope`` itself and nothing after it is joined by a space."""
    depth = 0
    for part in reversed(line):
        if Word("scope") in part.tests:
            return depth
        if part.join == " ":
            return None
        depth += part.join == ">"
    return None


@nu.host
def _Reader(cells: Mapping, entries: Mapping, parents: Mapping) -> Reader:  # noqa: N802
    return Reader(cells, entries, parents)


@nu.host
def _Matches(cell: str | Null, selector: str | Null, reader: Reader) -> bool:  # noqa: N802
    if is_null(selector):
        return False
    parsed = parse_selector(selector)
    return not is_null(cell) and reader.matches(cell, parsed)


@nu.host
def _Closest(cell: str | Null, selector: str | Null, reader: Reader) -> str | Null:  # noqa: N802
    if is_null(selector):
        return Null("for a selector that is NULL")
    parsed = parse_selector(selector)
    if is_null(cell):
        return cell
    return reader.closest(cell, parsed) or Null(f"that matches {selector!r} from {cell} up")


def reader() -> nu.Nu:
    """A :class:`Reader` of the store.

    Hold one for many uses of the two below, in the same ``atomic``, and what
    they all look at is read once.
    """
    return _Reader(Store.cells, Store.entries, Store.indexes.parents)


def matches(cell: nu.StrArg, selector: nu.StrArg, by: nu.Nu | None = None) -> nu.Nu:
    """Whether ``cell`` matches ``selector``. It is ``:scope`` itself.

    Nothing matches when either is NULL. ``by`` is the :func:`reader` to use, else a new one.
    """
    return _Matches(cell, selector, reader() if by is None else by)


def closest(cell: nu.StrArg, selector: nu.StrArg, by: nu.Nu | None = None) -> nu.Nu:
    """The first that matches of ``cell``, its parent, and so on up. ``cell`` is ``:scope``.

    NULL when none does, and when either is NULL. ``by`` is as in :func:`matches`.
    """
    return _Closest(cell, selector, reader() if by is None else by)


class Find(StreamQuery):
    """The cells inside a cell that match a selector, each once, in tree order.

    Args:
        cell: The id to start from, and what ``:scope`` is.
        selector: The text of the selector. Nothing is found when either is NULL.

    Yields:
        Ids, one at a time: the walk goes no further than the pull.
    """

    def __init__(self, cell: nu.StrArg, selector: nu.StrArg) -> None:
        super().__init__(cell, selector, Store.cells, Store.entries, Store.indexes.parents)

    @staticmethod
    def _open(cell: str | Null, selector: str | Null, *stored: Mapping) -> Iterator[str]:
        if is_null(selector):
            return iter(())
        parsed = parse_selector(selector)
        return iter(()) if is_null(cell) else Reader(*stored).below(cell, parsed)

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        def thunk(rt: Runtime) -> Iterator[str]:
            return self._open(*[child(rt) for child in children])

        return thunk

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        async def athunk(rt: Runtime) -> Iterator[str]:
            return self._open(*[await child(rt) for child in children])

        return athunk

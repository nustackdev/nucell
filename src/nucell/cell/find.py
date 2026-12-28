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
from nu.lang import Null, is_null
from nucell.lang.selector import Group, Holds, Word, parse_selector
from nucell.store import Store
from nucell.tree.walk import Walk, below


if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence

    from nucell.lang.selector import Line, Part, Selector, Test


__all__ = ["Find", "Reader", "closest", "matches", "reader", "select", "select_one"]


#: How much of each kind a :class:`Reader` keeps at hand.
KEPT = 4096

#: How many answers it keeps for one part of a selector.
KEPT_ANSWERS = 1 << 16

#: The function ``id``, a name that is taken by the ids of cells here.
_identity = id

_SCOPE = Word("scope")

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


class Reader:
    """The tree as a selector looks at it.

    Args:
        cells: The stored cells, by id.
        children: By id: what is directly inside, in order.
        parents: By id: the parent.

    What was read and found out is kept at hand for a while, so use one for one
    read. It can be of many cells: each says what ``:scope`` is.
    """

    def __init__(self, cells: Mapping, children: Mapping, parents: Mapping) -> None:
        self._children = children
        keep = lru_cache(KEPT)
        self._texts = keep(lambda id: _Texts(id, cells))
        self._parent = keep(parents.get)
        self._row = keep(self._row)
        # Where a join leads: from a part to the one before it, and the other way.
        self._back = {" ": self._above, ">": self._above, "+": self._before, "~": self._before}
        self._on = {" ": self._inside, ">": self._inside, "+": self._after, "~": self._after}
        # By the ``id()`` of a part: that part, so that it stays, and by cell what
        # ``_leads`` found. Those made with a ``:scope`` hold for that one only.
        self._answers: dict[int, tuple[Part, dict[str, bool]]] = {}
        self._scope = None

    def matches(self, id: str, selector: Selector) -> bool:
        """Whether the cell is what ``selector`` describes. It is ``:scope`` itself."""
        return self._fits_from(id, selector, _scope(id, selector))

    def closest(self, id: str, selector: Selector) -> str | None:
        """The first that fits of the cell, which is ``:scope``, its parent, and so on up."""
        scope = _scope(id, selector)
        while not self._fits_from(id, selector, scope):
            above = self._above(id)
            if not above:
                return None
            (id,) = above
        return id

    def below(self, id: str, selector: Selector) -> Iterator[str]:
        """The cells inside the cell, which is ``:scope``, that fit, in tree order."""
        depth, scope = _depth(selector), _scope(id, selector)
        inside = () if depth == 0 else below(id, self._children, depth)
        return (at for at in inside if self._fits_from(at, selector, scope))

    def _fits_from(self, id: str, selector: Selector, scope: str | None) -> bool:
        """Whether the cell fits when ``scope`` is ``:scope``. ``None``: nothing in it asks for that."""
        if scope is not None and scope != self._scope:
            self._scope = scope
            self._answers.clear()
        return self._fits(id, selector)

    def _fits(self, id: str, selector: Selector) -> bool:
        return any(self._is_part(id, line, len(line) - 1, -1) for line in selector.lines)

    # --- one step ---

    def _above(self, id: str) -> Sequence[str]:
        parent = self._parent(id)
        return () if parent is None else (parent,)

    def _inside(self, id: str) -> Iterable[str]:
        return self._children[id]["ids"]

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
    # A line is read back from its last part, and in ``:has`` on from its first:
    # ``way`` is -1 or 1.

    def _is_part(self, id: str, line: Line, n: int, way: int) -> bool:
        """Whether the cell is part ``n`` of ``line``, with the others that way where they have to be."""
        if not self._is(id, line[n]):
            return False
        return not 0 <= n + way < len(line) or self._leads(id, line, n + way, way)

    def _leads(self, id: str, line: Line, n: int, way: int) -> bool:
        """Whether there is a part ``n`` of ``line`` where its join leads to from the cell.

        On a long way, all cells passed get their answer too. So however many
        ask, each is passed once.
        """
        join = line[n if way > 0 else n + 1].join
        near = (self._on if way > 0 else self._back)[join]
        _, known = self._answers.setdefault(_identity(line[n]), (line[n], {}))
        if id in known:
            return known[id]
        if len(known) > KEPT_ANSWERS:
            known.clear()
        far = join in " ~"
        # The cells from ``id`` to where the walk is, and what is still to visit from each.
        passed, levels = [id], [iter(near(id))]
        while levels:
            for at in levels[-1]:
                if (far and known.get(at)) or self._is_part(at, line, n, way):
                    known.update(dict.fromkeys(passed, True))
                    return True
                if far and at not in known:
                    passed.append(at)
                    levels.append(iter(near(at)))
                    break
            else:
                levels.pop()
                known[passed.pop()] = False
        return False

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
                return any(self._leads(id, line, 0, 1) for line in selector.lines)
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


def _scope(id: str, selector: Selector) -> str | None:
    """``id``, or ``None`` when there is no ``:scope`` anywhere in ``selector``."""
    for line in selector.lines:
        for part in line:
            for test in part.tests:
                if _scope(id, test.selector) if isinstance(test, Group) else test == _SCOPE:
                    return id
    return None


def _depth(selector: Selector) -> int | None:
    """How many levels below ``:scope`` a cell that fits can be at most. ``None``: any number."""
    depths = [_depth_of(line) for line in selector.lines]
    return None if None in depths else max(depths)


def _depth_of(line: Line) -> int | None:
    """Known when a part is ``:scope`` itself and nothing after it is joined by a space."""
    depth = 0
    for part in reversed(line):
        if _SCOPE in part.tests:
            return depth
        if part.join == " ":
            return None
        depth += part.join == ">"
    return None


@nu.host
def _Reader(cells: Mapping, children: Mapping, parents: Mapping) -> Reader:  # noqa: N802
    return Reader(cells, children, parents)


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

    Hold one for many uses of what is below, in the same ``atomic``, and what
    they all look at is read once.
    """
    return _Reader(Store.cells, Store.cell_children, Store.indexes.cells.parent)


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


class Find(Walk):
    """The cells inside a cell that match a selector, each once, in tree order.

    Args:
        cell: The id to start from, and what ``:scope`` is.
        selector: The text of the selector. Nothing is found when either is NULL.
        by: The :func:`reader` to use.

    Yields:
        Ids, one at a time: the walk goes no further than the pull.
    """

    def __init__(self, cell: nu.StrArg, selector: nu.StrArg, by: nu.Nu) -> None:
        super().__init__(cell, selector, by)

    @staticmethod
    def _open(cell: str | Null, selector: str | Null, by: Reader) -> Iterator[str]:
        if is_null(selector):
            return iter(())
        parsed = parse_selector(selector)
        return iter(()) if is_null(cell) else by.below(cell, parsed)


def select(cell: nu.StrArg, selector: nu.StrArg, by: nu.Nu | None = None) -> nu.Iterator:
    """The cells inside ``cell`` that match ``selector``. ``by`` is as in :func:`matches`."""
    return nu.Iterator(Find(cell, selector, reader() if by is None else by))


def select_one(cell: nu.StrArg, selector: nu.StrArg, by: nu.Nu | None = None) -> nu.Nu:
    """The first that :func:`select` finds, or NULL."""
    return select(cell, selector, by).first(nu.NullForm())

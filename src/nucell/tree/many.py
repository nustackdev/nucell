"""``Many``: what Cells and Runs have in common, each being any number of a forest."""

from __future__ import annotations

from contextvars import ContextVar
from functools import cache
from typing import TYPE_CHECKING, Generic, TypeVar

import nu
import nustd.itertools as it
import nustd.kv as kv
from nu.lang import UNSET

from . import walk
from .one import One


if TYPE_CHECKING:
    from collections.abc import Callable

    from typing_extensions import Self

    from nu.lang import NoneArg

    from .walk import AfterArg


__all__ = ["Many"]


OneT = TypeVar("OneT", bound=One)


#: How many functions the one that is being built is inside of.
_depth: ContextVar[int] = ContextVar("depth", default=0)


@cache
def _held(depth: int) -> type[nu.Shape]:
    """The Shape that holds the id for a function inside ``depth`` others."""

    class Item(nu.Shape):
        id = nu.StrRef.slot()

    return Item


def _on(one: type[OneT], function: Callable[[OneT], nu.Nu]) -> Callable[[nu.Ref], nu.Nu]:
    """``function``, that takes a ``one``, as one that takes an id.

    A function inside another has its own item and still reads the one of the
    outer, also when both are the same function. The inner one is built while
    the outer is, so how deep it is tells the two apart. A new Shape for each
    would too, but nu keeps every Shape it has seen.
    """
    depth = _depth.get()
    item = _held(depth)
    before = _depth.set(depth + 1)
    try:
        body = function(one(item.id))
    finally:
        _depth.reset(before)
    return lambda id: nu.let(item, body, id=id)


class Many(nu.Iterator[str], Generic[OneT]):
    """Any number of a forest, each once, in the order they are found.

    A stream of ids, so it goes wherever a stream goes. The walks of a
    :class:`~nucell.tree.One` give one, and :meth:`of` makes one from single ones.

    Down from one the order is tree order. Up and backwards, the nearest is first.
    Nothing is sorted, as that would read everything before the first.

    **There may be a million**, so nothing is read before it is pulled, unless a method says
    so. :meth:`take` gives the first so many. ``tops()``, what a ``by_`` finds and
    the children of one can also start elsewhere, and read nothing of what they pass over::

        team.children().take(100)
        team.children(after=last).take(100)             # the next ones
        team.children(after=last).exists()              # whether there are more
        Runs.by_cell(team, reverse=True).take(20)       # the newest

    - ``reverse=True`` gives the last first.
    - ``after`` is the one to go on from, in the direction they come. ``None`` is the start. It
      counts where it is now: after one that was moved comes what follows it there. One that is
      not among them any more, or reads NULL, raises :class:`~nucell.errors.Missing`. Only
      ``tops()`` and ``by_`` of cells, which come in the order of their ids, go on from where
      it was.

    **Functions** given to ``map``, ``filter``, ``exclude`` and ``each`` get the
    :class:`~nucell.tree.One` whose turn it is. They are called once, to build the term, so
    there is no Python ``if`` on what it has. Each is read when its turn comes.
    For one state of everything, put ``kv.atomic`` around it all, the end too.

    **What one can do**, many can. A step or a walk goes from every one of
    them, and gives what all found, each once.

    The rest of ``nu.Iterator`` is here too, like ``to_list()``, ``count()`` and
    ``reversed()``, which read them all. It gives and takes plain ids.
    """

    #: What a function gets, and what a single one of these is.
    _one: type[OneT]

    # --- found in the whole forest ---

    @classmethod
    def tops(cls, *, after: AfterArg = UNSET, reverse: nu.BoolArg = False) -> Self:
        """The ones with no parent: the top of every tree. For the rest see the class."""
        return cls(kv.atomic(walk.tops(cls._one._rows, after=after, reverse=reverse)))

    @classmethod
    def on_tops_change(cls) -> nu.Nu[str]:
        """Told when one becomes a top, as a new one may, or is one no more. Hands on its id."""
        return walk.on_ids_change(cls._one._rows.tops)

    @classmethod
    def _by(
        cls,
        index: nu.DictRef,
        word: nu.StrArg,
        *,
        after: AfterArg = UNSET,
        reverse: nu.BoolArg = False,
    ) -> Self:
        """The ones that ``index`` lists under ``word``."""
        rows = cls._one._rows
        return cls(kv.atomic(walk.listed(rows, index, word, after=after, reverse=reverse)))

    @classmethod
    def _on_by(cls, index: nu.DictRef, word: nu.StrArg, what: str) -> nu.Nu[str]:
        """Told when what :meth:`_by` finds changes. ``what`` the word is, for the error.

        Any word can be watched, also one that nothing has yet.

        Raises:
            Missing: The word reads NULL, when the subscription opens.
        """
        return walk.on_ids_change(index[walk.given(word, what)].ids)

    # --- which ones ---

    def filter(self, test: Callable[[OneT], nu.BoolArg] | OneT | Self | nu.ListArg[str]) -> Self:
        """The ones that fit ``test``: a function, or some to be one of.

        Raises:
            TypeError: ``test`` is neither.
        """
        return self._tested(test, nu.Filter)

    def exclude(self, test: Callable[[OneT], nu.BoolArg] | OneT | Self | nu.ListArg[str]) -> Self:
        """The ones that don't fit ``test``. All that ``filter`` leaves out. Raises as it does."""
        return self._tested(test, lambda ids, fits: it.filterfalse(fits, ids))

    def _tested(self, test: object, keep: Callable[[nu.Nu, Callable], nu.Nu]) -> Self:
        """What ``keep`` leaves of it, given it and a function from an id to whether that fits."""
        ours = isinstance(test, (self._one, type(self)))
        if isinstance(test, (One, Many)) and not ours:
            raise self._no_test(test)
        if callable(test):
            return type(self)(keep(self, _on(self._one, test)))
        if ours or isinstance(test, (nu.Iterator, nu.List, list)):

            def one_of(these: nu.Ref) -> nu.Nu:
                return keep(self, lambda id: these.contains(id))

            return type(self)(kv.atomic(nu.let(one_of, these=self.of(test).to_set())))
        raise self._no_test(test)

    def _no_test(self, test: object) -> TypeError:
        one = self._one.__name__
        return TypeError(f"a test is a function, a {one} or some to be one of, not {test!r}")

    def union(self, *others: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> Self:
        """These and then ``others``, each once."""
        return self.of(self, *others)

    @classmethod
    def of(cls, *some: nu.StrArg | nu.ListArg[str] | nu.Iterator) -> Self:
        """These, each once. The ones that are not there are left out."""
        return cls(kv.atomic(walk.gather(cls._one._rows, *some)))

    def take(self, limit: nu.IntArg | NoneArg) -> Self:
        """The first ``limit`` of them, all with ``None``. Reads no further."""
        return type(self)(kv.atomic(it.islice(self, limit)))

    def reversed(self) -> nu.Iterator[str]:
        """The last one first. Reads them all before that.

        ``reverse=True`` where they come from starts at the end: ``team.children(reverse=True)``.
        """
        return super().reversed()

    # --- one of them, or a value ---

    def first(self) -> OneT:
        """The first one. None when there are none. Reads no further."""
        return self._one(nu.First(self, nu.NullForm()))

    def last(self) -> OneT:
        """The last one. None when there are none.

        Reads no other when these are ``tops()``, what a ``by_`` finds, or the children of one,
        with no ``after``. Else, also after a ``filter``, it reads them all. Then
        ``reverse=True`` and :meth:`first` read less.
        """
        (ids,) = nu.tree.children(self)
        if isinstance(ids, kv.Snapshot):
            (ids,) = nu.tree.children(ids)
        return self._one(kv.atomic(walk.last(ids)))

    def nth(self, n: nu.IntArg) -> OneT:
        """The one at ``n``, from 0. None when there is none at ``n``. Reads no further."""

        def body(at: nu.Ref) -> nu.Nu:
            numbered = nu.Iterator(nu.Enumerate(self)).filter(lambda pair: pair[0] == at)
            return numbered.map(lambda pair: pair[1]).first(nu.NullForm())

        return self._one(nu.let(body, at=nu.Fallback(n, -1)))

    def exists(self) -> nu.Bool:
        """Whether there is any."""
        return self.first().exists()

    def map(self, transform: Callable[[OneT], nu.Nu]) -> nu.Iterator:
        """What ``transform`` reads of each, a stream."""
        return nu.Iterator(nu.Map(self, _on(self._one, transform)))

    def each(self, body: Callable[[OneT], nu.Nu]) -> nu.Nu:
        """Do ``body`` for each, one after the other. Yields nothing.

        All are found before the first is done, so ``body`` may change the tree, and may wait.
        """
        return nu.ForEachDo(self.to_list(), _on(self._one, body))

    # --- what one can do, for every one of them ---

    def _step(self, step: Callable[[OneT], OneT]) -> Self:
        """The one that ``step`` leads to from each, where there is one."""
        found = self.map(step).filter(lambda id: id.is_null().not_())
        return type(self)(kv.atomic(found.unique()))

    def _walk(self, find: Callable[[OneT], Many]) -> Self:
        """All that ``find`` finds from each."""
        return type(self)(kv.atomic(self.map(find).flatten().unique()))

    def parent(self) -> Self:
        """The parent of each."""
        return self._step(lambda one: one.parent())

    def first_child(self) -> Self:
        """The first child of each."""
        return self._step(lambda one: one.first_child())

    def last_child(self) -> Self:
        """The last child of each."""
        return self._step(lambda one: one.last_child())

    def next(self) -> Self:
        """The sibling right after each."""
        return self._step(lambda one: one.next())

    def previous(self) -> Self:
        """The sibling right before each."""
        return self._step(lambda one: one.previous())

    def top(self) -> Self:
        """The top of the tree of each."""
        return self._step(lambda one: one.top())

    def children(self) -> Self:
        """The children of all."""
        return self._walk(lambda one: one.children())

    def descendants(self, depth: nu.IntArg | NoneArg = None) -> Self:
        """All inside any of them, at most ``depth`` levels below it. ``None`` for all."""
        return self._walk(lambda one: one.descendants(depth))

    def ancestors(self) -> Self:
        """All above any of them."""
        return self._walk(lambda one: one.ancestors())

    def siblings(self) -> Self:
        """The siblings of all. One of them is among these when it is a sibling of another."""
        return self._walk(lambda one: one.siblings())

    def next_all(self) -> Self:
        """All siblings after any of them."""
        return self._walk(lambda one: one.next_all())

    def previous_all(self) -> Self:
        """All siblings before any of them."""
        return self._walk(lambda one: one.previous_all())

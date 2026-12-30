"""``One``: what a Cell and a Run have in common, each being one of a forest."""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar

import nu
import nustd.kv as kv
from nu.lang import UNSET, Form, Surface

from . import walk


if TYPE_CHECKING:
    from typing_extensions import Self

    from nu.lang import NoneArg

    from .many import Many
    from .walk import AfterArg


__all__ = ["One"]


ManyT = TypeVar("ManyT", bound="Many")


class One(Surface, Form[str], Generic[ManyT]):
    """One of a forest, or none. Yields its id, or NULL.

    It is looked up again on every use. When there is none, ``exists()`` is
    false, a step leads to none, walks are empty and so on: nothing raises.

    **Walks** to many give a :class:`~nucell.tree.Many`, a stream. It reads as
    it is pulled and keeps one snapshot open until it is drained, so all of a
    walk is one state of the store:

    - on its own, a loop over it may change the tree. It goes on yielding what
      was there when it started.
    - inside an ``atomic`` it reads what that ``atomic`` writes. Take
      ``.to_list()`` first and change after, or use ``each``, which does.
    - don't wait in a loop over it: the snapshot stays open meanwhile. In
      ``each`` you may.
    """

    #: Where its forest is stored.
    _rows: walk.Rows
    #: What it gives when there can be many.
    _many: type[ManyT]

    @classmethod
    def from_id(cls, id: nu.StrArg) -> Self:
        """The one with this id, wherever it is. None when the store has no such id."""
        return cls(kv.atomic(walk.look_up(cls._rows, id)))

    @property
    def _key(self) -> nu.Nu:
        """The id, ``""`` when there is none. Nothing is ever stored under ``""``."""
        return nu.Fallback(self, "")

    @property
    def id(self) -> nu.Str:
        """Its id."""
        return nu.Str(self)

    def exists(self) -> nu.Bool:
        """Whether there is one."""
        return self.is_null().not_()

    # --- steps to one ---

    def parent(self) -> Self:
        """The one it is directly inside. None for a top."""
        return type(self)(kv.atomic(walk.parent(self._rows, self)))

    def first_child(self) -> Self:
        """The first one directly inside it."""
        return type(self)(kv.atomic(walk.first_child(self._rows, self)))

    def last_child(self) -> Self:
        """The last one directly inside it."""
        return type(self)(kv.atomic(walk.last_child(self._rows, self)))

    def next(self) -> Self:
        """The sibling right after it."""
        return type(self)(kv.atomic(walk.next(self._rows, self)))

    def previous(self) -> Self:
        """The sibling right before it."""
        return type(self)(kv.atomic(walk.previous(self._rows, self)))

    def top(self) -> Self:
        """The top of its tree. Itself, if it is one."""
        return type(self)(kv.atomic(walk.top(self._rows, self)))

    # --- steps to many ---

    def children(self, *, after: AfterArg = UNSET, reverse: nu.BoolArg = False) -> ManyT:
        """The ones directly inside it, in order.

        Args:
            after: The one to start past, as :class:`~nucell.tree.Many` says.
            reverse: Whether the last comes first.
        """
        return self._many._by(self._rows.children, self, after=after, reverse=reverse)

    def descendants(self, depth: nu.IntArg | NoneArg = None) -> ManyT:
        """All inside it, in tree order: each before what is inside it.

        Args:
            depth: How many levels to go down at most, 1 for its children. ``None`` for all.
        """
        return self._many(kv.atomic(walk.Below(self._rows, self, depth)))

    def ancestors(self) -> ManyT:
        """All above it: its parent first, the top last."""
        return self._many(kv.atomic(walk.ancestors(self._rows, self)))

    def siblings(self) -> ManyT:
        """The other children of its parent, in order."""
        return self._many(kv.atomic(walk.siblings(self._rows, self)))

    def next_all(self) -> ManyT:
        """All siblings after it, in order."""
        return self._many(kv.atomic(walk.next_all(self._rows, self)))

    def previous_all(self) -> ManyT:
        """All siblings before it, the nearest first."""
        return self._many(kv.atomic(walk.previous_all(self._rows, self)))

    # --- questions ---

    def is_top(self) -> nu.Bool:
        """Whether it has no parent, so it is the top of a tree."""
        return nu.Bool(kv.atomic(walk.is_top(self._rows, self)))

    def contains(self, other: nu.StrArg) -> nu.Bool:
        """Whether ``other`` is inside it, or is it."""
        return nu.Bool(kv.atomic(walk.contains(self._rows, self, other)))

    def is_before(self, other: nu.StrArg) -> nu.Bool:
        """Whether it comes before ``other`` in tree order. It comes before what is inside it.

        False when they are the same, or in two trees.
        """
        return nu.Bool(kv.atomic(walk.is_before(self._rows, self, other)))

    # --- watching ---

    def on_children_change(self) -> nu.Nu[str]:
        """Told when a child comes, goes or gets another place. Hands on the child's id.

        What a child has says nothing here.

        Raises:
            Missing: There is none, when the subscription opens.
        """
        return walk.on_ids_change(self._rows.children[walk.known(self._rows, self)].ids)

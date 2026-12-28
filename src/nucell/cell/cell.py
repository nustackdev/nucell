"""``Cell``: a term that says how to reach one cell.

It yields the id of the cell, looked up again on every use, or NULL when there
is none. So a ``Cell`` goes wherever an id goes::

    ideas = Cell.from_path("/team/ideas")
    ideas.name.fallback("nothing there")
    attach(ideas, Cell.from_id("h1").parent())

Every read has its own ``atomic``, so it sees one state of the store, and is
part of a bigger ``atomic`` around it.
"""

from __future__ import annotations

from operator import itemgetter
from typing import Any

import nu
import nustd.kv as kv
from nu.lang import Form, Null, Surface, is_null
from nucell.lang.path import UP, parse_path
from nucell.store import ROOT, Store

from .find import Find, closest, matches
from .walk import follow, known, look_up, path_to, upwards


__all__ = ["Cell"]


def _from_root(path: str | Null) -> str | Null:
    """``path``, refused when it does not start at the root."""
    if not is_null(path) and not parse_path(path).absolute:
        msg = f"path {path!r} has no start: use .at({path!r}) on the cell it starts from"
        raise ValueError(msg)
    return path


_FromRoot = nu.host(_from_root, name="FromRoot")


class Cell(Surface, Form[str]):
    """One cell, or none. Yields its id, or NULL.

    Make one with :meth:`from_path` or :meth:`from_id`, or from another with
    :meth:`at` and :meth:`parent`.

    What a cell has is a property: ``id``, ``name``, ``cls``, ``attributes``,
    and of its content ``spec``, ``version``, ``args``.
    What has to be looked for is a method: ``path()``, ``parent()``,
    ``children()``, ``select(...)``.

    **When there is no cell**, ``exists()`` is false, ``parent`` leads to
    none and so does ``at``, unless its path starts with ``/``. Properties and
    ``path()`` read NULL, streams are empty and nothing matches.
    ``.fallback(...)`` is safe on a NULL, other methods of the value are not:
    ``cell.cls.contains("web")`` raises, so write ``cell.matches(".web")``, or
    check ``exists()`` first. A path, selector or id that reads NULL itself is
    like a cell that is not there. A change or a watch raises
    :class:`~nucell.errors.Missing`, saying where it looked.

    **Streams** yield ids:
    ``cell.children().map(lambda id: Cell.from_id(id).name)``. A stream reads as it is
    pulled and keeps one snapshot open until it is drained, so all of it is
    one state of the store:

    - on its own, a loop over it may change the tree. It goes on yielding what
      was there when it started.
    - inside an ``atomic`` it reads what that ``atomic`` writes. Take
      ``.to_list()`` first and change after.
    - don't wait in a loop over it: the snapshot stays open meanwhile.

    **Watches** are ``on_change``, ``on_content_change``, ``on_entry_change``
    and ``on_children_change``. Each opens a subscription for a reactive flow such
    as ``nu.ReactEvery``, or ``nu.Reconcile``, which also looks once at the
    start::

        nu.ReactEvery(Cell.from_path("/team").on_children_change(), lambda child: ...)

    A notice says "look again" and hands on an id. It is no record: one change
    may give several, and a rare one is lost.

    The cell is looked up once, when the subscription opens. From then on it is
    about that cell, by id: it goes along when the cell is renamed, moved or
    detached. When a path leads to another cell later, the subscription does
    not follow. A flow that cares about the path has to open it again.
    """

    @classmethod
    def from_path(cls, path: nu.StrArg) -> Cell:
        """The cell at ``path``, which starts with ``/``.

        Raises:
            ValueError: Not a path, or a relative one.
        """
        return cls(ROOT).at(_FromRoot(path))

    @classmethod
    def from_id(cls, id: nu.StrArg) -> Cell:
        """The cell with this id, attached or not. None when the store has no such id."""
        return cls(kv.atomic(look_up(id)))

    def at(self, path: nu.StrArg) -> Cell:
        """The cell ``path`` leads to from this one. One that starts with ``/`` starts at the root.

        Raises:
            ValueError: Not a path.
        """
        return Cell(kv.atomic(follow(path, self)))

    @property
    def _key(self) -> nu.Nu:
        """The id, ``""`` when there is no cell. Nothing is ever stored under ``""``."""
        return nu.Fallback(self, "")

    # --- what it has ---

    def exists(self) -> nu.Bool:
        """Whether there is a cell."""
        return self.is_null().not_()

    @property
    def id(self) -> nu.Str:
        """Its id."""
        return nu.Str(self)

    @property
    def name(self) -> nu.Str:
        """Its name. NULL while it has none."""
        return nu.Str(kv.atomic(Store.cells[self._key].name))

    @property
    def cls(self) -> nu.List:
        """Its class, a list."""
        return nu.List(kv.atomic(Store.cells[self._key].cls))

    @property
    def attributes(self) -> nu.Dict:
        """Its attributes, a dict."""
        return nu.Dict(kv.atomic(Store.cells[self._key].attributes))

    @property
    def spec(self) -> nu.Str:
        """The id of the Spec it holds. NULL while it has no content, as the next two."""
        return nu.Str(kv.atomic(Store.content[self._key].spec))

    @property
    def version(self) -> nu.Str:
        """The version of the Spec, as it was given."""
        return nu.Str(kv.atomic(Store.content[self._key].version))

    @property
    def args(self) -> nu.Str:
        """The args for the Spec: Python source that sets ``args``. ``""`` when there are none."""
        return nu.Str(kv.atomic(Store.content[self._key].args))

    def path(self) -> nu.Str:
        """The path that leads to it from the root. NULL when none does: the cell is detached."""
        return nu.Str(kv.atomic(path_to(self)))

    # --- walking ---

    def parent(self) -> Cell:
        """The cell it is in. None for root and a cell with no entry."""
        return self.at(UP)

    def children(self) -> nu.Iterator:
        """The ids directly inside it, in order."""
        return self.select(":scope > *")

    def siblings(self) -> nu.Iterator:
        """The ids of the other children of its parent, in order."""

        def body(me: nu.Ref) -> nu.Nu:
            return Cell(me).parent().children().filter(lambda id: id != me)

        return nu.Iterator(kv.atomic(nu.let(body, me=self._key)))

    def ancestors(self) -> nu.Iterator:
        """The ids above it: its parent first, the top last."""
        return nu.Iterator(kv.atomic(upwards(self)[1:].iter()))

    def descendants(self) -> nu.Iterator:
        """The ids of all cells below it, in tree order."""
        return self.select("*")

    # --- selecting ---
    # A selector sees the whole tree this cell is in, what is above it too. This cell is
    # its ``:scope``. A NULL selector finds nothing. One that is wrong raises a ValueError.

    def select(self, selector: nu.StrArg) -> nu.Iterator:
        """The cells inside this one that match ``selector``, in tree order.

        What the others have counts wherever they are: ``.board .web`` finds a
        ``.web`` in here also when the ``.board`` is above. Write
        ``:scope > .web`` for the ones directly inside.

        Reads as it is pulled.

        Raises:
            ValueError: Not a selector.
        """
        return nu.Iterator(kv.atomic(Find(self, selector)))

    def select_one(self, selector: nu.StrArg) -> Cell:
        """The first cell :meth:`select` finds.

        Raises:
            ValueError: Not a selector.
        """
        return Cell(kv.atomic(nu.Iterator(Find(self, selector)).first(nu.NullForm())))

    def matches(self, selector: nu.StrArg) -> nu.Bool:
        """Whether this cell is what ``selector`` describes.

        Raises:
            ValueError: Not a selector.
        """
        return nu.Bool(kv.atomic(matches(self, selector)))

    def closest(self, selector: nu.StrArg) -> Cell:
        """The nearest cell that matches: this one, its parent, and so on up.

        Raises:
            ValueError: Not a selector.
        """
        return Cell(kv.atomic(closest(self, selector)))

    # --- watching ---
    # A stored key is ("/", "cells", id, "cls"), or ("/", ..., id) for the other two.

    def on_change(self) -> nu.Nu[Any]:
        """Told when its name, class or attributes change. Hands on its id."""
        return kv.atomic(Store.cells[known(self)].on_change(emit=itemgetter(2)))

    def on_content_change(self) -> nu.Nu[Any]:
        """Told when its content is set: a Spec, a version or args. Hands on its id."""
        return kv.atomic(Store.content[known(self)].on_change(emit=itemgetter(2)))

    def on_entry_change(self) -> nu.Nu[Any]:
        """Told when it is attached, moved, reordered or detached. Hands on its id.

        What happens to its siblings or its ancestors says nothing here.
        """
        return kv.atomic(Store.indexes.parents[known(self)].on_change(emit=itemgetter(-1)))

    def on_children_change(self) -> nu.Nu[Any]:
        """Told when a child is attached, moved, reordered or detached. Hands on the child's id.

        What a child has, its name too, says nothing here.
        """
        children = Store.entries[known(self)].children
        return kv.atomic(children.on_children_change(emit=itemgetter(-1)))

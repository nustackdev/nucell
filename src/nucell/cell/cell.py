"""``Cell``: a term that says how to reach one cell. ``Cells``: how to reach many.

It yields the id of the cell, looked up again on every use, or NULL when there
is none. So a ``Cell`` goes wherever an id goes::

    ideas = Cell.from_path("/team/ideas")
    ideas.name.fallback("nothing there")
    Cell.from_id("h1").parent().append(ideas)

Every read, walk and change has its own ``atomic``, so it sees one state of the
store, and is part of a bigger ``atomic`` around it. A function given to
``map`` or ``filter`` reads on its own, for each cell.
"""

from __future__ import annotations

from collections.abc import Callable
from operator import itemgetter
from typing import TYPE_CHECKING, TypeAlias, Union

import nu
import nustd.kv as kv
from nu.lang import UNSET, Null, Unset, is_null
from nucell.lang.path import parse_path
from nucell.lang.selector import parse_selector
from nucell.store import ROOT, Store
from nucell.tree import Many, One

from . import ops
from .find import closest, matches, reader, select, select_one
from .reach import CELLS, follow, known, path_to


if TYPE_CHECKING:
    from nu.lang import NoneArg

    from .ops.checks import AttributeArg, Change


__all__ = ["Cell", "CellArg", "Cells", "CellsArg", "Test"]


#: One cell. Text is an id, never a path.
CellArg: TypeAlias = Union["Cell", nu.StrArg]

#: Any number of cells. A list keeps its own order.
CellsArg: TypeAlias = Union[CellArg, "Cells", nu.ListArg[str]]

#: What a cell has to fit: a selector, a function that gets the cell, or some cells to be one of.
Test: TypeAlias = Union[nu.StrArg, Callable[["Cell"], nu.BoolArg], "Cell", "Cells", nu.ListArg[str]]


@nu.host
def _FromRoot(path: str | Null) -> str | Null:  # noqa: N802
    """``path``, refused when it does not start at the root."""
    if not is_null(path) and not parse_path(path).absolute:
        msg = f"path {path!r} has no start: write cell / {path!r}, with the cell it starts from"
        raise ValueError(msg)
    return path


class Cell(One["Cells"]):
    """One cell, or none. Yields its id, or NULL.

    Make one with :meth:`from_path` or :meth:`from_id`, or from another with
    ``/`` and the steps::

        team / "ideas"
        me / "../alice"
        me.parent().first_child()

    What a cell has is a property: ``id``, ``name``, ``cls``, ``attributes``,
    and of its content ``spec``, ``version``, ``args``.
    What has to be looked for is a method: ``path()``, ``parent()``,
    ``children()``, ``select(...)``. So is what changes it: ``append(...)``,
    ``set_name(...)``, ``add_class(...)``.

    **When there is no cell**, ``exists()`` is false, a step leads to none and
    so does ``/``, unless its path starts with ``/``. Properties and
    ``path()`` read NULL, walks are empty and nothing matches.
    ``.fallback(...)`` is safe on a NULL, other methods of the value are not:
    ``cell.cls.contains("web")`` raises, so write ``cell.matches(".web")``, or
    check ``exists()`` first. A path, selector or id that reads NULL itself is
    like a cell that is not there. A change or a watch raises
    :class:`~nucell.errors.Missing`, saying where it looked.

    **Walks** give one ``Cell`` or :class:`Cells`, see :class:`~nucell.tree.One`.

    **Watches** are ``on_change``, ``on_content_change``, ``on_entry_change``
    and ``on_children_change``. Each opens a subscription for a reactive flow such
    as ``nu.ReactEvery``, or ``nu.Reconcile``, which also looks once at the
    start::

        nu.ReactEvery(Cell.from_path("/team").on_children_change(), lambda child: ...)

    A notice says "look again" and hands on an id. It is no record: one change
    may give several, and a rare one is lost.

    The cell is looked up once, when the subscription opens. From then on it is
    about that cell, by id: it goes along when the cell is renamed or moved,
    also out of its tree. When a path leads to another cell later, the subscription
    does not follow. A flow that cares about the path has to open it again.
    """

    _rows = CELLS

    @classmethod
    def from_path(cls, path: nu.StrArg) -> Cell:
        """The cell at ``path``, which starts with ``/``.

        Raises:
            ValueError: Not a path, or a relative one.
        """
        return cls(ROOT) / _FromRoot(path)

    def __truediv__(self, path: nu.StrArg) -> Cell:
        """The cell ``path`` leads to from this one. One that starts with ``/`` starts at the root.

        Raises:
            ValueError: Not a path.
        """
        return Cell(kv.atomic(follow(path, self)))

    # --- what it has ---

    @property
    def name(self) -> nu.Str:
        """Its name. NULL while it has none."""
        return nu.Str(kv.atomic(Store.cells[self._key].name))

    @property
    def cls(self) -> nu.List[str]:
        """Its class, a list."""
        return nu.List(kv.atomic(Store.cells[self._key].cls))

    @property
    def attributes(self) -> nu.Dict[str, object]:
        """Its attributes, a dict."""
        return nu.Dict(kv.atomic(Store.cells[self._key].attributes))

    @property
    def spec(self) -> nu.Str:
        """The id of the Spec it holds. NULL while it has no content, as the next two."""
        return nu.Str(kv.atomic(Store.cell_content[self._key].spec))

    @property
    def version(self) -> nu.Str:
        """The version of the Spec, as it was given."""
        return nu.Str(kv.atomic(Store.cell_content[self._key].version))

    @property
    def args(self) -> nu.Str:
        """The args for the Spec: Python source that sets ``args``. ``""`` when there are none."""
        return nu.Str(kv.atomic(Store.cell_content[self._key].args))

    def path(self) -> nu.Str:
        """The path that leads to it from the root. NULL when it is not under root."""
        return nu.Str(kv.atomic(path_to(self)))

    # --- changes ---
    # Each is one commit, all or nothing, and part of a bigger ``atomic`` around it.
    # Arguments are read once, before anything is written. One that reads NULL is Refused.

    def clone(
        self,
        *,
        subtree: nu.BoolArg = False,
        name: nu.StrArg | Unset = UNSET,
        into: nu.Ref,
    ) -> Change:
        """Make a copy, a top with an id of its own, which ``into`` is set to.

        Its content is copied, its Runs and State are not. With ``subtree``
        all cells inside it are copied too. ``name`` is for the copy, which
        else has the name of this cell.

        Raises:
            Missing: There is no cell.
            Exists: No free id was found.
            Refused: ``name`` is not a slug.
        """
        return ops.clone(self, subtree=subtree, name=name, into=into)

    def append(self, *cells: CellsArg) -> Change:
        """Put cells into it as its last children.

        Takes any number: a ``Cell``, an id, a stream or a list of ids. They
        go in side by side, in the order given. One that has a parent is
        moved, with all inside it. One given twice counts where it was given
        last. When one is inside another, both end up directly in here. So it
        is wherever cells are placed.

        A cell that only changes its place among its siblings keeps its entry,
        and whoever watches it or its parent is told. One that is in its place
        already is left alone.

        Raises:
            Missing: This cell is not there, or one of ``cells``.
            Exists: Two siblings would have the same name.
            Refused: One of ``cells`` is root, has no name, or this cell is
                inside it.
        """
        return ops.append(self, *cells)

    def prepend(self, *cells: CellsArg) -> Change:
        """Put cells into it as its first children. Else as :meth:`append`."""
        return ops.prepend(self, *cells)

    def before(self, *cells: CellsArg) -> Change:
        """Put cells right before it. It may be one of them.

        Raises:
            Missing: As :meth:`append`.
            Exists: As :meth:`append`.
            Refused: As :meth:`append`, or this cell has no parent.
        """
        return ops.before(self, *cells)

    def after(self, *cells: CellsArg) -> Change:
        """Put cells right after it. Else as :meth:`before`."""
        return ops.after(self, *cells)

    def replace_with(self, *cells: CellsArg) -> Change:
        """Put cells where it is and detach it, unless it is one of them.

        One of them may have its name. Raises as :meth:`before`.
        """
        return ops.replace_with(self, *cells)

    def replace_children(self, *cells: CellsArg) -> Change:
        """Make these its children, and detach the ones it had. Raises as :meth:`append`."""
        return ops.replace_children(self, *cells)

    def detach(self) -> Change:
        """Take it out of its parent, with all inside it, so that it is a top. It keeps its name.

        One that has no parent is left as it is.

        Raises:
            Missing: There is no cell.
            Refused: It is root.
        """
        return ops.detach(self)

    def set_name(self, name: nu.StrArg | NoneArg) -> Change:
        """Give it another name. ``None`` takes it away, only when it has no parent.

        Raises:
            Missing: There is no cell.
            Exists: A sibling has the name.
            Refused: Not a slug, or ``None`` for a cell that has a parent.
        """
        return ops.set_name(self, name)

    def set_attribute(self, name: nu.StrArg, value: AttributeArg) -> Change:
        """Set one attribute and leave the others alone.

        Raises:
            Missing: There is no cell.
            Refused: ``name`` is not a slug, or is id, name or class, or
                ``value`` is not a str, int, float or bool.
        """
        return ops.set_attribute(self, name, value)

    def remove_attribute(self, name: nu.StrArg) -> Change:
        """Remove one attribute. Nothing happens when it has none of that name.

        Raises:
            Missing: There is no cell.
            Refused: ``name`` is one that no attribute can have.
        """
        return ops.remove_attribute(self, name)

    def set_attributes(self, attributes: nu.DictArg[str, AttributeArg]) -> Change:
        """Replace all attributes. Raises as :meth:`set_attribute`."""
        return ops.set_attributes(self, attributes)

    def add_class(self, *names: nu.StrArg) -> Change:
        """Add names to its class. One that is there already stays as it is.

        Raises:
            Missing: There is no cell.
            Refused: A name is not a slug.
        """
        return ops.add_class(self, *names)

    def remove_class(self, *names: nu.StrArg) -> Change:
        """Take names out of its class. One that is not there is fine. Raises as :meth:`add_class`."""
        return ops.remove_class(self, *names)

    def toggle_class(self, name: nu.StrArg, on: nu.BoolArg | Unset = UNSET) -> Change:
        """Add a name to its class, or take it out when it is there. ``on`` decides it instead.

        Raises as :meth:`add_class`.
        """
        return ops.toggle_class(self, name, on)

    def set_class(self, names: nu.ListArg[str]) -> Change:
        """Replace its whole class. It is kept as it is given. Raises as :meth:`add_class`."""
        return ops.set_class(self, names)

    def set_content(self, spec: nu.StrArg, version: nu.StrArg, args: nu.StrArg = "") -> Change:
        """Set which Spec it holds, in which version and with what args. Replaces what it had.

        Only written down. Whether there is such a Spec, and what the args say,
        is not looked at, so its package doesn't have to be installed.

        Args:
            spec: The id of the Spec, ``<package>.<name>``.
            version: The version of the Spec, a text.
            args: Python source that sets ``args`` to a dict, by parameter of
                the Spec: ``args = {"start": 3}``. Any Python may come before
                it, imports too. ``""`` for no args.

        Raises:
            Missing: There is no cell.
            Refused: ``spec`` is not an id, ``version`` not a text or empty, or
                ``args`` not a text.
        """
        return ops.set_content(self, spec, version, args)

    # --- selecting ---
    # A selector sees the whole tree this cell is in, what is above it too. This cell is
    # its ``:scope``. A NULL selector finds nothing. One that is wrong raises a ValueError.

    def select(self, selector: nu.StrArg) -> Cells:
        """The cells inside this one that match ``selector``, in tree order.

        What the others have counts wherever they are: ``.board .web`` finds a
        ``.web`` in here also when the ``.board`` is above. Write
        ``:scope > .web`` for the ones directly inside.

        Reads as it is pulled.

        Raises:
            ValueError: Not a selector.
        """
        return Cells(kv.atomic(select(self, selector)))

    def select_one(self, selector: nu.StrArg) -> Cell:
        """The first cell :meth:`select` finds.

        Raises:
            ValueError: Not a selector.
        """
        return Cell(kv.atomic(select_one(self, selector)))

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
    # A stored key is ("/", "cells", id, "cls"), or ("/", ..., id) when it is about a place.

    def on_change(self) -> nu.Nu[str]:
        """Told when its name, class or attributes change. Hands on its id."""
        return kv.atomic(Store.cells[known(self)].on_change(emit=itemgetter(2)))

    def on_entry_change(self) -> nu.Nu[str]:
        """Told when it is placed, moved, reordered or taken out. Hands on its id.

        What happens to its siblings or its ancestors says nothing here.
        """
        return kv.atomic(Store.indexes.cells.parent[known(self)].on_change(emit=itemgetter(-1)))

    def on_content_change(self) -> nu.Nu[str]:
        """Told when its content is set: a Spec, a version or args. Hands on its id."""
        return kv.atomic(Store.cell_content[known(self)].on_change(emit=itemgetter(2)))


# --- many ---


@nu.host
def _Checked(selector: str | Null) -> str | Null:  # noqa: N802
    """``selector``, refused when it is none. A stream may turn out to have no cell to try it on."""
    if not is_null(selector):
        parse_selector(selector)
    return selector


def _with_selector(selector: nu.StrArg, find: Callable[[nu.Ref, nu.Ref], nu.Nu]) -> Cells:
    """What ``find`` finds by ``selector``, read and checked once, and a reader for all of it."""
    # In a list, as it may read NULL.
    body = nu.let(
        lambda held, by: find(held[0], by), held=nu.List.of(_Checked(selector)), by=reader()
    )
    return Cells(kv.atomic(body))


class Cells(Many[Cell]):
    """Any number of cells, each once, in the order they are found.

    A stream of ids. The walks of a :class:`Cell` give one, and :meth:`of` makes
    one from single cells. What it shares with any stream of a forest, and how
    its functions are used, is said in :class:`~nucell.tree.Many`::

        team.children().filter(lambda c: c.name != "ideas")
        kv.atomic(team.children().map(lambda c: c.path()).to_list())

    A ``map`` in a ``map`` gives a stream of streams, so end the inner one::

        team.children().map(lambda a: a.children().map(lambda b: a.name + b.name).to_list())

    A test, for ``filter`` and ``exclude``, can also be a selector. A change is of
    all of them or of none.

    **Lookups** are ``tops()``, ``by_name(...)``, ``by_class(...)``,
    ``by_attribute(...)`` and ``by_spec(...)``. Each asks an index of the whole
    store, tops and what is in them, and scans nothing::

        Cells.by_class("page")
        Cells.tops().select(".web")

    They come in no order that means something. ``select`` is the other
    question: what is inside one cell, in tree order. A word that no cell has, or that
    reads NULL, finds none.

    **Watches** are the same names with ``on_`` and ``_change``, like
    ``on_by_class_change("page")``. Each is told of a cell that comes to what the lookup finds
    and of one that goes, and hands on its id. It can be opened before there is any. The word is
    read once, when the subscription opens, and one that reads NULL raises
    :class:`~nucell.errors.Missing`. Else they are as those of a :class:`Cell`.
    """

    _one = Cell

    # --- all of the store that have something ---

    @classmethod
    def by_name(cls, name: nu.StrArg) -> Cells:
        """The cells called ``name``."""
        return cls._by(Store.indexes.cells.by_name, name)

    @classmethod
    def by_class(cls, word: nu.StrArg) -> Cells:
        """The cells with ``word`` in their class."""
        return cls._by(Store.indexes.cells.by_class, word)

    @classmethod
    def by_attribute(cls, name: nu.StrArg) -> Cells:
        """The cells that have the attribute ``name``, whatever its value."""
        return cls._by(Store.indexes.cells.by_attribute, name)

    @classmethod
    def by_spec(cls, spec: nu.StrArg) -> Cells:
        """The cells that hold the Spec with the id ``spec``, in any version."""
        return cls._by(Store.indexes.cells.by_spec, spec)

    @classmethod
    def on_by_name_change(cls, name: nu.StrArg) -> nu.Nu[str]:
        """Told when a cell gets the name or gives it up."""
        return cls._on_by(Store.indexes.cells.by_name, name, "name")

    @classmethod
    def on_by_class_change(cls, word: nu.StrArg) -> nu.Nu[str]:
        """Told when ``word`` comes into the class of a cell or goes out of it."""
        return cls._on_by(Store.indexes.cells.by_class, word, "class")

    @classmethod
    def on_by_attribute_change(cls, name: nu.StrArg) -> nu.Nu[str]:
        """Told when a cell gets the attribute or loses it. Another value says nothing here."""
        return cls._on_by(Store.indexes.cells.by_attribute, name, "attribute")

    @classmethod
    def on_by_spec_change(cls, spec: nu.StrArg) -> nu.Nu[str]:
        """Told when a cell gets the Spec as its content, or another in its place."""
        return cls._on_by(Store.indexes.cells.by_spec, spec, "spec")

    # --- which ones ---

    def filter(self, test: Test) -> Cells:
        """The ones that fit ``test``: a selector, a function, or some cells to be one of.

        Raises:
            ValueError: Not a selector.
        """
        return super().filter(test)

    def exclude(self, test: Test) -> Cells:
        """The ones that don't fit ``test``. All that ``filter`` leaves out.

        Raises:
            ValueError: Not a selector.
        """
        return super().exclude(test)

    def _tested_by_text(self, test: nu.StrArg, keep: Callable[[nu.Nu, Callable], nu.Nu]) -> Cells:
        def matching(selector: nu.Ref, by: nu.Ref) -> nu.Nu:
            return keep(self, lambda id: matches(id, selector, by))

        return _with_selector(test, matching)

    # --- selecting, from every one of them ---

    def select(self, selector: nu.StrArg) -> Cells:
        """All that ``selector`` finds inside any of them.

        Raises:
            ValueError: Not a selector.
        """
        return _with_selector(
            selector, lambda text, by: self._walk(lambda cell: Cells(select(cell, text, by)))
        )

    def select_one(self, selector: nu.StrArg) -> Cells:
        """The first that ``selector`` finds inside each.

        Raises:
            ValueError: Not a selector.
        """
        return _with_selector(
            selector, lambda text, by: self._step(lambda cell: Cell(select_one(cell, text, by)))
        )

    def closest(self, selector: nu.StrArg) -> Cells:
        """The nearest that matches, for each: itself, its parent, and so on up.

        Raises:
            ValueError: Not a selector.
        """
        return _with_selector(
            selector, lambda text, by: self._step(lambda cell: Cell(closest(cell, text, by)))
        )

    # --- changes of every one of them ---
    # All are changed, or none when one is refused. With none of them nothing is written.
    # They raise what the same one of a Cell does.

    def detach(self) -> Change:
        """Take each out of its parent, with all inside it."""
        return ops.detach(self)

    def set_attribute(self, name: nu.StrArg, value: AttributeArg) -> Change:
        """Set one attribute of each."""
        return ops.set_attribute(self, name, value)

    def remove_attribute(self, name: nu.StrArg) -> Change:
        """Remove one attribute from each that has it."""
        return ops.remove_attribute(self, name)

    def add_class(self, *names: nu.StrArg) -> Change:
        """Add names to the class of each."""
        return ops.add_class(self, *names)

    def remove_class(self, *names: nu.StrArg) -> Change:
        """Take names out of the class of each."""
        return ops.remove_class(self, *names)

    def toggle_class(self, name: nu.StrArg, on: nu.BoolArg | Unset = UNSET) -> Change:
        """Add a name to the class of each that doesn't have it, and take it from the others.

        ``on`` decides it for all instead.
        """
        return ops.toggle_class(self, name, on)

    def wrap_all(self, parent: CellArg) -> Change:
        """Put ``parent`` where the first of them is, and all of them into it.

        They go in as its last children. A ``parent`` that is inside one of them is
        taken out of it first.

        Raises:
            Missing: One of them is not there, or ``parent``.
            Exists: Two siblings would have the same name.
            Refused: The first has no parent, ``parent`` is one of them, or
                one of all these can't be placed.
        """
        return ops.wrap_all(self, parent)

    def unwrap(self) -> Change:
        """Detach the parent of each, and put all its children in its place.

        One with no parent is left as it is.

        Raises:
            Missing: One of them is not there.
            Exists: Two siblings would have the same name.
            Refused: Such a parent has no parent itself.
        """
        return ops.unwrap(self)


Cell._many = Cells

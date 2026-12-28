"""``Run``: a term that says how to reach what is written down of one run. ``Runs``: of many.

They are to runs what :class:`~nucell.cell.Cell` and :class:`~nucell.cell.Cells` are to
cells. A run is a child of the one whose program started it. It never moves and has no
name, so there are no paths and no changes.
"""

from __future__ import annotations

from operator import itemgetter
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell.cell import Cell
from nucell.store import GOING, Store
from nucell.tree import Many, One, Rows, walk


if TYPE_CHECKING:
    from nu.lang import NoneArg


__all__ = ["RUNS", "Run", "Runs", "known", "known_or_none"]


#: The rows of the runs, for the walks.
RUNS = Rows(
    "run",
    Store.runs,
    Store.run_children,
    Store.indexes.runs.parent,
    Store.indexes.runs.tops,
)


def known(run: nu.StrArg) -> nu.Nu:
    """The id of ``run``, for what needs one.

    Raises:
        Missing: It is NULL, a ``Run`` that leads nowhere, or an id that is no run.
    """
    return walk.known(RUNS, run)


def known_or_none(run: nu.StrArg | NoneArg) -> nu.Nu:
    """As :func:`known`, but ``None`` is no run and stays ``None``."""
    # In a list, as it may read NULL.
    return nu.let(lambda held: nu.If(held[0].is_(None), None, known(held[0])), held=nu.List.of(run))


class Run(One["Runs"]):
    """One run, or none. Yields its id, or NULL.

    Make one with :meth:`from_id`. As with a :class:`~nucell.cell.Cell`, what
    it has is a property, what has to be looked for is a method, and all of it
    reads NULL or is empty when there is no run. **Walks** give one ``Run`` or
    :class:`Runs`, see :class:`~nucell.tree.One`::

        me = Run.from_id(Here.run)
        me.children().each(lambda run: nu.print(run.cell.path(), run.exit))

    A run that is going has no ``ended_at`` and no ``exit``. Neither has one
    whose process died, so its ``state`` stays ``going``.
    """

    _rows = RUNS

    # --- what it has ---

    @property
    def cell(self) -> Cell:
        """The cell it is a run of."""
        return Cell(kv.atomic(Store.runs[self._key].cell))

    @property
    def spec(self) -> nu.Str:
        """The id of the Spec the cell held when the run began. NULL when it had no content, as the next two."""
        return nu.Str(kv.atomic(Store.runs[self._key].spec))

    @property
    def version(self) -> nu.Str:
        """The version of the Spec the cell named then."""
        return nu.Str(kv.atomic(Store.runs[self._key].version))

    @property
    def args(self) -> nu.Str:
        """The args the cell had then."""
        return nu.Str(kv.atomic(Store.runs[self._key].args))

    @property
    def started_at(self) -> nu.Float:
        """When it began, in seconds since the epoch."""
        return nu.Float(kv.atomic(Store.runs[self._key].started_at))

    @property
    def ended_at(self) -> nu.Float:
        """When it ended. NULL until then, as ``exit``."""
        return nu.Float(kv.atomic(Store.runs[self._key].ended_at))

    @property
    def exit(self) -> nu.Str:
        """How it ended: ``ok``, ``failed`` or ``cancelled``."""
        return nu.Str(kv.atomic(Store.runs[self._key].exit))

    @property
    def state(self) -> nu.Str:
        """``going`` until it ends, then its ``exit``."""

        def body(me: nu.Ref) -> nu.Nu:
            state = Store.runs[me].exit.fallback(GOING)
            return nu.If(Store.runs.contains(me), state, nu.NullForm())

        return nu.Str(kv.atomic(nu.let(body, me=self._key)))

    @property
    def error(self) -> nu.Str:
        """What went wrong. NULL unless it failed."""
        return nu.Str(kv.atomic(Store.runs[self._key].error))

    # --- watching ---

    def on_change(self) -> nu.Nu[str]:
        """Told when it ends. Hands on its id. For a reactive flow, as the watches of a ``Cell``.

        Raises:
            Missing: No such run, when the subscription opens.
        """
        # A stored key is ("/", "runs", id, "exit").
        return kv.atomic(Store.runs[known(self)].on_change(emit=itemgetter(2)))


# --- many ---


class Runs(Many[Run]):
    """Any number of runs, each once, in the order they are found.

    A stream of ids. The walks of a :class:`Run` give one, :meth:`of` makes one from
    single runs, and the others look them up. What it shares with any stream of a forest,
    and how its functions are used, is said in :class:`~nucell.tree.Many`::

        Runs.by_cell(team).last().error
        Runs.by_state("going").map(lambda run: run.cell.path())

    **Lookups** are ``tops()``, ``by_cell(...)``, ``by_spec(...)`` and ``by_state(...)``. Each
    asks an index and scans nothing. The first three give runs in the order they began, by the
    clock of the machine: one that begins after the clock was set back can come too early. One
    that nothing is found by, or that reads NULL, finds none.

    **Watches** are the same names with ``on_`` and ``_change``, like
    ``on_by_state_change("going")``. Each is told of a run that comes to what the lookup
    finds and of one that goes, and hands on its id. It can be opened before there is any.
    What it is by is read once, when the subscription opens, and one that reads NULL raises
    :class:`~nucell.errors.Missing`. Else they are as those of a ``Cell``.
    """

    _one = Run

    # --- looked up ---

    @classmethod
    def by_cell(cls, cell: nu.StrArg) -> Runs:
        """All runs of ``cell``, in the order they began."""
        return cls._by(Store.indexes.runs.by_cell, cell)

    @classmethod
    def on_by_cell_change(cls, cell: nu.StrArg) -> nu.Nu[str]:
        """Told when a run of ``cell`` begins."""
        return cls._on_by(Store.indexes.runs.by_cell, cell, "cell")

    @classmethod
    def by_spec(cls, spec: nu.StrArg) -> Runs:
        """All runs that began with this Spec, by its id, in the order they began."""
        return cls._by(Store.indexes.runs.by_spec, spec)

    @classmethod
    def on_by_spec_change(cls, spec: nu.StrArg) -> nu.Nu[str]:
        """Told when a run with this Spec begins."""
        return cls._on_by(Store.indexes.runs.by_spec, spec, "spec")

    @classmethod
    def by_state(cls, state: nu.StrArg) -> Runs:
        """The runs that are ``going``, or that ended ``ok``, ``failed`` or ``cancelled``.

        In the order they got there. One whose process died stays among the ``going``.
        """
        return cls._by(Store.indexes.runs.by_state, state)

    @classmethod
    def on_by_state_change(cls, state: nu.StrArg) -> nu.Nu[str]:
        """Told when a run gets into this state, or out of it: for ``going``, when any begins or ends."""
        return cls._on_by(Store.indexes.runs.by_state, state, "state")


Run._many = Runs

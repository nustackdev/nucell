"""Reading a ticket: what is wanted, what was tried, and how it stands."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.run import Run

from .shapes import kept


__all__ = ["attempts", "is_running", "last_attempt", "status", "ticket"]


def ticket(cell: nu.StrArg) -> kv.ShapeRef:
    """The ticket of ``cell``: a kv ref to read and watch. Written by the four words only.

    ::

        kv.atomic(ticket(cell).again)
        nu.ReactEvery(kv.atomic(ticket(cell).on_change()), ...)

    What it has is in :class:`~.shapes.Ticket`. All of it reads NULL when nobody
    ever asked for the cell, or there is none.
    """
    # Nothing is ever kept under "", so it reads NULL when there is no cell.
    return kept().tickets[nu.Fallback(cell, "")]


def last_attempt(cell: nu.StrArg) -> kv.ShapeRef:
    """The last :class:`~.shapes.Attempt` on the ticket of ``cell``. All of it reads NULL when there is none."""
    held = ticket(cell).attempts
    return held[held.last(default=0)]


def attempts(cell: nu.StrArg) -> nu.List:
    """The last attempts at ``cell`` as dicts, oldest first, with the fields of :class:`~.shapes.Attempt`.

    How one went is in its Run: ``Run.from_id(attempt["run"]).exit``.
    """
    held = ticket(cell).attempts
    return nu.List(kv.atomic(nu.If(held.exists(), nu.list(held.values()), nu.Literal([]))))


def is_running(cell: nu.StrArg) -> nu.Bool:
    """Whether the last attempt at ``cell`` has begun and not ended."""
    last = last_attempt(cell)
    over = nu.Or(last.error.exists(), Run.from_id(last.run).exit.is_null().not_())
    return nu.Bool(kv.atomic(nu.And(last.exists(), nu.Not(over))))


def status(cell: nu.StrArg) -> nu.Str:
    """How the ticket of ``cell`` stands. NULL when it has none.

    - ``running``: its Run is going, or just about to begin.
    - ``waiting``: it will run: soon, or when the wait is over, or once ``ctl`` runs.
      Only one with ``never`` that was cut off will not: it is ``done`` once ``ctl`` runs.
    - ``stopped``: it stays down until it is started or restarted.
    - ``done``: nothing is left to do. The last attempt says how it went.
    """
    held = ticket(cell)
    due = nu.If(is_running(cell), "running", "waiting")
    stands = nu.If(held.stopped, "stopped", nu.If(kept().wanted[cell].exists(), due, "done"))
    return nu.Str(kv.atomic(nu.If(held.exists(), stands, nu.NullForm())))

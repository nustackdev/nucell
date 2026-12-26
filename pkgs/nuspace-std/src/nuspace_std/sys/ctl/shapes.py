"""What ``/sys/ctl`` keeps in its State.

::

    State of ctl
    ├── tickets[cell]           again, asked, restarted, stopped, by
    │   └── attempts[number]    run, ask, why, by, tries, error
    └── wanted[cell]            the ask its turn is for

Tickets stay, so they are read by id and never listed. ``ctl`` follows
``wanted``, which has only the cells with something to do now. A **turn** goes
from an ask until nothing is left to do. A restart begins another.
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell import Cell
from nuspace_std.state import state


__all__ = ["ATTEMPTS", "CTL", "ENDS", "Attempt", "Kept", "Ticket", "kept"]


#: The cell.
CTL = Cell.from_path("/sys/ctl")

#: How many attempts a ticket holds, the last ones.
ATTEMPTS = 20

#: In ``wanted``, in place of an ask: the cell is stopped, and has to end.
ENDS = 0


class Attempt(nu.Shape):
    """``ctl`` tried to run the cell."""

    #: The id of its Run. Absent until that began, and when it never did.
    run = kv.StrRef.slot()
    #: The ``asked`` of the ticket when it began.
    ask = kv.IntRef.slot()
    #: ``asked``, ``restarted``, ``failed before``, ``ended before`` or ``cut off``.
    why = kv.StrRef.slot()
    #: Who asked, ``""`` when nobody did or it isn't known.
    by = kv.StrRef.slot()
    #: Which one it is since the last good end, from 1. ``try`` is taken in Python.
    tries = kv.IntRef.slot()
    #: Why there is no Run. Absent when there is one.
    error = kv.StrRef.slot()


class Ticket(nu.Shape):
    """What is wanted of one cell."""

    #: ``never``, ``on-failure`` or ``always``.
    again = kv.StrRef.slot()
    #: One up with each ask.
    asked = kv.IntRef.slot()
    #: Which ask was the last restart, 0 for none.
    restarted = kv.IntRef.slot()
    stopped = kv.BoolRef.slot()
    #: Who asked last, or stopped it, a cell by its id. ``""`` when it isn't known.
    by = kv.StrRef.slot()
    #: By number, from 1. The last :data:`ATTEMPTS`.
    attempts = kv.LogDictRef.slot(Attempt, key=int)


class Kept(nu.Shape):
    """All of it."""

    #: By cell id: every one there ever was.
    tickets = kv.DictRef.slot(Ticket)
    #: By cell id: the ask its turn is for, or :data:`ENDS`.
    wanted = kv.DictRef.slot(int)


def kept() -> kv.ShapeRef:
    """What ``ctl`` keeps, for any program.

    Raises:
        Missing: There is no ``/sys/ctl``, when it is read, written or watched.
    """
    return state(Kept, CTL)

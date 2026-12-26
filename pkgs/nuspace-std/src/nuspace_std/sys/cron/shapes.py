"""What ``/sys/cron`` keeps in its State.

::

    State of cron
    └── times[cell]
        ├── every       seconds, since
        ├── at          clock, weekdays, since
        └── opened      the opening it was last asked for

``since`` is when it last asked, or when the time was set. The next time follows
from that and is stored nowhere. Only cells that have a time are here.
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell import Cell
from nuspace_std.state import state
from nustd.datetime.kv import TimeRef


__all__ = ["CRON", "WEEKDAYS", "At", "Every", "Kept", "Times", "kept"]


#: The cell.
CRON = Cell.from_path("/sys/cron")

#: The days of a week, in order.
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class Every(nu.Shape):
    """Again and again."""

    seconds = kv.FloatRef.slot()
    #: Seconds since the epoch, as below.
    since = kv.FloatRef.slot()


class At(nu.Shape):
    """At a time of the day."""

    #: By the clock of the machine.
    clock = TimeRef.slot()
    #: Some of :data:`WEEKDAYS`.
    weekdays = kv.PrimitiveListRef.slot()
    since = kv.FloatRef.slot()


class Times(nu.Shape):
    """When one cell is woken. What isn't wanted is absent."""

    every = kv.ShapeRef.slot(Every)
    at = kv.ShapeRef.slot(At)
    #: The run of ``ctl`` it was last asked for, or the one it was set in. ``""`` before the first.
    opened = kv.StrRef.slot()


class Kept(nu.Shape):
    """All of it."""

    #: By cell id.
    times = kv.DictRef.slot(Times)


def kept() -> kv.ShapeRef:
    """What ``cron`` keeps, for any program.

    Raises:
        Missing: There is no ``/sys/cron``, when it is read, written or watched.
    """
    return state(Kept, CRON)

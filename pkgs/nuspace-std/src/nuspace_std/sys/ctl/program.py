"""``ctl``: the program of ``/sys/ctl``."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace_std.state.refs import keys_of

from .arm import arm, leave
from .shapes import kept
from .ticket import ticket


__all__ = ["ctl"]


def ctl(*, shortest: nu.FloatArg = 0.5, longest: nu.FloatArg = 30.0) -> nu.Nu:
    """Run every cell whose ticket says so, side by side, and again as it says.

    It follows the tickets for as long as it runs, and all it runs ends with
    it. What was cut off that way is run again by the next one, unless its
    ``again`` is ``never``.

    It never ends by itself, and needs the ``State`` store and ``nu.arun``. One
    at a time per space: a script that could be started twice takes a lock.

    Args:
        shortest: Seconds of the shortest wait before a cell is run again.
        longest: Seconds of the longest one.
    """
    wanted, waits = kept().wanted, {"shortest": shortest, "longest": longest}
    cells = kv.atomic(keys_of(wanted))

    def once(cell: nu.Ref) -> nu.Nu:
        return kv.atomic(nu.IfDo(ticket(cell).again == "never", leave(cell)))

    moved = kv.atomic(wanted.on_children_change())
    follow = nu.ReconcileLatestEach(cells, moved, lambda cell: arm(cell, waits))
    # One that runs only once and was cut off had its turn.
    return nu.ForEachDo(cells, once) >> follow

"""``reaction``: a change wakes a cell."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace_std.sys import ctl


__all__ = ["reaction"]


def reaction(change: nu.Nu, wake: nu.StrArg) -> nu.Nu:
    """Wake a cell on every change, by asking ``/sys/ctl``.

    Only what changes while it runs counts. However many changes come while the
    cell runs, it runs once more afterwards. It never ends by itself, and needs
    ``nu.arun``.

    Args:
        change: What to watch: a watch of a :class:`~nuspace.cell.Cell`, or of a
            place in State, as ``state(Inbox, chat).on_change()``.
        wake: The cell to wake.

    Raises:
        Missing: What is watched isn't there, or ``wake`` isn't when a change comes.
    """
    return nu.ReactEvery(kv.atomic(change), ctl.wake(wake))

"""``printed``: what a run printed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.run import Here

from .shapes import Printed


if TYPE_CHECKING:
    import nu
    import nustd.kv as kv


__all__ = ["printed"]


def printed(run: nu.StrArg = Here.run) -> kv.RingRef:
    """The last lines that ``run`` printed: a kv ref to read and watch.

    Each is ``[time, "stdout" or "stderr", text]``, the oldest first. For a run
    that printed nothing ``exists()`` is false, and reading the lines raises.

    Args:
        run: The run, by id or as a :class:`~nuspace.run.Run`. It is not looked
            up. Left out, the one that is going.
    """
    return Printed.runs[run].lines

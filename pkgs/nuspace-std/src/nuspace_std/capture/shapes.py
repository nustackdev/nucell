"""The root shape of the ``Printed`` store: what programs printed, by run id."""

from __future__ import annotations

import nu
import nustd.kv as kv


__all__ = ["CAP", "Printed", "RunLines"]


#: How many lines are kept of a run. Past it the oldest drop.
CAP = 200


class RunLines(nu.Shape):
    """What one run printed."""

    #: ``[time, "stdout" or "stderr", text]`` each, the oldest first.
    lines = kv.RingRef.slot(list, capacity=CAP)


class Printed(nu.Shape):
    """The root shape, and the tag its store is bound under. It needs nothing made ready."""

    #: By run id. Only runs that printed something.
    runs = kv.DictRef.slot(RunLines)

"""``/sys/cron``: is it time? Times per cell say when, and this cell wakes it.

::

    every(cell, 3600)                          # each hour
    at(cell, "03:00")                          # each day, by the clock of the machine
    at(cell, "09:00", ["mon", "fri"])          # only on these
    at_open(cell)                              # each time the system opens
    remove(cell)                               # none of them

They only write the times, also while nothing runs, and a cell can have one of
each. They are by id, so they hold for a cell that is taken out of the tree:
``remove`` them first. What a wake does is up to ``ctl``: a cell that is running runs once more
afterwards, one that is stopped stays so.

- :mod:`.shapes`: the times, in the State of the cell.
- :mod:`.times`: ``times`` and ``next_time``, which read them.
- :mod:`.ops`: the four words.
- :mod:`.program`: ``cron``, the program, which is a Spec too.
- :mod:`.init`: ``init_cron``, which adds the cell.
"""

from .init import init_cron
from .ops import at, at_open, every, remove
from .program import cron
from .shapes import CRON
from .times import next_time, times


__all__ = [
    "CRON",
    "at",
    "at_open",
    "cron",
    "every",
    "init_cron",
    "next_time",
    "remove",
    "times",
]

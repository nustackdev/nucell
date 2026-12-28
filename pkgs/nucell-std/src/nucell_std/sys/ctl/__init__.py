"""``/sys/ctl``: what should run, and does it? A ticket per cell says it, and this cell makes it true.

::

    start(cell, again="always")     # run it, and again as this says
    wake(cell)                      # once more, unless it is stopped
    restart(cell)                   # end it and begin again
    stop(cell)                      # end it, and it stays down

They only write the ticket, also while nothing runs. It is by id, so a cell that
is taken out of the tree runs on: ``stop`` it first.

A script makes the cell and keeps it running, with the ``State`` store bound and
``keep`` from ``orchestration``::

    init_store() >> init_ctl() >> keep(run(CTL))

- :mod:`.shapes`: a ticket and its attempts, in the State of the cell.
- :mod:`.ticket`: ``ticket``, ``attempts`` and ``status``, which read them.
- :mod:`.ops`: the four words.
- :mod:`.arm`: what is done for one ticket.
- :mod:`.program`: ``ctl``, the program, which is a Spec too.
- :mod:`.init`: ``init_ctl``, which adds the cell.
"""

from .init import init_ctl
from .ops import restart, start, stop, wake
from .program import ctl
from .shapes import CTL
from .ticket import attempts, status, ticket


__all__ = [
    "CTL",
    "attempts",
    "ctl",
    "init_ctl",
    "restart",
    "start",
    "status",
    "stop",
    "ticket",
    "wake",
]

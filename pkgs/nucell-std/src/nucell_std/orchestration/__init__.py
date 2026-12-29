"""Terms for the program of a cell that runs other cells.

::

    keep(run(sync), again="always")     # one thing, again and again
    supervise()                         # my children, for as long as I run
    run_all()                           # my children once, until all are done

    stop(run)                           # ask whoever runs it with the last two
    restart(run)
    restart_child(cell)                 # the same for a child of this run, by its cell

They work as long as the program they are in, and know nothing of where a cell
runs. ``supervise`` and ``run_all`` need the ``State`` store, and are Specs too.

- :mod:`.keep`: ``keep``. All about failing and waiting is there.
- :mod:`.supervise` and :mod:`.run_all`: many cells, side by side.
- :mod:`.asks`: ``stop``, ``restart`` and ``restart_child``, and where they are written.
- :mod:`.arm`: what both do for one child.
"""

from .asks import restart, restart_child, stop
from .keep import keep
from .run_all import run_all
from .supervise import supervise


__all__ = ["keep", "restart", "restart_child", "run_all", "stop", "supervise"]

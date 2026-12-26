"""What programs print, kept by run in a store of its own.

Bind any ``nustd.kv`` navigator under the tag ``Printed``. Put ``capture`` around what
prints, and anybody reads it::

    kv.sqlite_navigator(path, tags=(Printed,))

    capture(work)

    kv.atomic(nu.list(printed(run)))

The last ``CAP`` lines of a run are kept. Catching is done by ``nustd.capture``.

- :mod:`.bracket`: ``capture``, a program whose output is kept.
- :mod:`.shapes`: the root shape, ``Printed``, which is the tag, and ``CAP``.
- :mod:`.refs`: ``printed``, the lines of one run.
- :mod:`.save`: ``save``, which puts there what was caught so far.
"""

from .bracket import capture
from .refs import printed
from .save import save
from .shapes import CAP, Printed


__all__ = ["CAP", "Printed", "capture", "printed", "save"]

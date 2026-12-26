"""What programs print, kept by run in a store of its own.

Bind any ``nustd.kv`` navigator under the tag ``Printed``. A program catches what a
part of it prints and saves it, and anybody reads it::

    kv.sqlite_navigator(path, tags=(Printed,))

    capture(CAP, body=nu.TryCatch(work, finally_=save(final=True)))

    kv.atomic(nu.list(printed(run)))

Catching is ``nustd.capture``'s ``capture``, in reach here too. ``CAP`` is how many
lines are kept of a run, so holding more of them in memory is of no use.

- :mod:`.shapes`: the root shape, ``Printed``, which is the tag, and ``CAP``.
- :mod:`.refs`: ``printed``, the lines of one run.
- :mod:`.save`: ``save``, which puts there what was caught.
"""

from nustd.capture import capture

from .refs import printed
from .save import save
from .shapes import CAP, Printed


__all__ = ["CAP", "Printed", "capture", "printed", "save"]

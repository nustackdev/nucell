"""Rules for the everyday cases, each for the cells with a class.

A script takes them, leaves them out, or adds its own::

    gpu = lambda cell: cell.cls.contains("gpu"), in_pool("gpu")
    rules([gpu, *presets], body=program)

One that sends the program elsewhere goes first, so its output is captured there.
The first two need a ``pool``, the last the store of ``Printed``.
"""

from __future__ import annotations

from nucell_std.capture import capture
from nucell_std.pool import in_process


__all__ = ["presets"]


#: The rules, the outermost first.
presets = [
    # Runs in a worker of its own.
    (lambda cell: cell.cls.contains("mp-proc"), in_process),
    # The same, for each child of such a cell.
    (lambda cell: cell.parent().cls.fallback([]).contains("mp-children"), in_process),
    # Has its output kept.
    (lambda cell: cell.cls.contains("capture"), capture),
]

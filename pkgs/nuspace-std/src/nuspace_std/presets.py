"""Rules for the everyday cases, a class and a transform each.

A script takes them, leaves them out, or adds its own::

    rules({".gpu": in_pool("gpu"), **presets}, body=program)

One that sends the program elsewhere goes first, so its output is captured there.
The first two need a ``pool``, the last the store of ``Printed``.
"""

from __future__ import annotations

from nuspace_std.capture import capture
from nuspace_std.pool import in_process


__all__ = ["presets"]


#: Transforms by selector, the outermost first.
presets = {
    # Runs in a worker of its own.
    ".mp-proc": in_process,
    # The same, for each child of such a cell.
    ".mp-children > *": in_process,
    # Has its output kept.
    ".capture": capture,
}
